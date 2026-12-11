"""Map layer utilities for the stations map Dash app."""

import base64
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import geopandas as gpd
import rioxarray  # noqa: F401
from guardian.shortcuts import get_objects_for_user
from rasterio.warp import transform_bounds
from rio_tiler.colormap import cmap
from rio_tiler.io import Reader
from rio_tiler.io.xarray import XarrayReader
from rio_tiler.models import ImageData

from importing.models import FileType, MapLayerImport

from .map_layer_storage import get_map_layer_path, open_netcdf

_TARGET_MAPBOX_COORDS_CRS = "EPSG:4326"
"""Provides coordinates in lon/lat rather than Mercator meters."""
_TARGET_RASTER_RENDER_CRS = "EPSG:3857"
"""Provides Mercator meters for rendering raster data in Mapbox."""

_GEOJSON_TYPE_TO_LAYER = {
    "Point": "circle",
    "MultiPoint": "circle",
    "LineString": "line",
    "MultiLineString": "line",
    "Polygon": "fill",
    "MultiPolygon": "fill",
}
_VECTOR_COLOR = "#ff0000"
_CIRCLE_RADIUS = 6
_LINE_WIDTH = 2

_DEFAULT_LAYER_STYLE = {
    "opacity": 0.75,
    "below": "traces",
}

logger = logging.getLogger(__name__)


def _create_timestamped_layer_entries(layer: MapLayerImport) -> list[dict[str, Any]]:
    """Create entries containing the metadata for each timestamp of a NetCDF map layer.

    Args:
        layer: MapLayerImport instance representing a NetCDF layer.

    Returns:
        List of dictionaries containing metadata for each timestamped map layer entry.
    """
    layer_index = []
    for i, timestamp in enumerate(layer.timestamps):
        layer_id = f"maplayer-{layer.pk}-{i}"
        name = f"{layer.name} ({timestamp})"
        layer_index.append(
            {
                "id": layer_id,
                "name": name,
                "mtime": layer.updated_at.timestamp(),
                "file_name": layer.file.name,
                "file_type": layer.file_type,
                "variable": layer.variable,
                "order": i,
            }
        )
    return layer_index


def _create_layer_entries(layer: MapLayerImport) -> list[dict[str, Any]]:
    """Create entries containing the metadata for each map layer.

    NetCDF layers are handled separately, as an entry is created for each timestamp.

    Args:
        layer: MapLayerImport instance to create entries for.

    Returns:
        List of dictionaries containing metadata for each map layer entry.
    """
    if layer.file_type == FileType.NETCDF:
        return _create_timestamped_layer_entries(layer)

    layer_id = f"maplayer-{layer.pk}"
    return [
        {
            "id": layer_id,
            "name": str(layer.name),
            "mtime": layer.updated_at.timestamp(),
            "file_name": layer.file.name,
            "file_type": layer.file_type,
        }
    ]


def available_map_layers_by_id(user: Any | None) -> dict[str, dict[str, Any]]:
    """Return user-viewable map layers keyed by dash dropdown id.

    Args:
        user: Django user used to resolve object-level permissions.

    Returns:
        Layer metadata keyed by maplayer id. Returns an empty dict when the
            user is None or lookup fails.
    """
    if user is None:
        return {}

    try:
        queryset = get_objects_for_user(
            user,
            "importing.view_maplayerimport",
            klass=MapLayerImport,
        )
    except Exception as e:
        logger.error("Error occurred while fetching available map layers: %s", e)
        return {}

    layer_index: dict[str, dict[str, str | float]] = {}
    for layer in queryset.order_by("name", "pk"):
        entries = _create_layer_entries(layer)
        for entry in entries:
            layer_index[entry["id"]] = entry

    return layer_index


# helpers for map layer rendering


def _bounds_to_lonlat_coordinates(bounds: tuple, src_crs: str) -> list[list[float]]:
    """Transform a (left, bottom, right, top) bounds tuple into lon/lat corner
    coordinates ordered for mapbox image layers.

    Args:
        bounds: Sequence of (left, bottom, right, top) in src_crs units.
        src_crs: CRS the bounds are expressed in.

    Returns:
        Corner coordinates ordered [top-left, top-right,
            bottom-right, bottom-left].
    """
    left, bottom, right, top = bounds

    try:
        left, bottom, right, top = transform_bounds(
            src_crs,
            _TARGET_MAPBOX_COORDS_CRS,
            left,
            bottom,
            right,
            top,
        )
    except Exception as exc:
        raise ValueError(
            "GeoTIFF coordinates could not be transformed to lon/lat."
        ) from exc

    if not (-180 <= left <= 180 and -180 <= right <= 180):
        raise ValueError("GeoTIFF coordinates must be valid lon/lat values.")
    if not (-90 <= bottom <= 90 and -90 <= top <= 90):
        raise ValueError("GeoTIFF coordinates must be valid lon/lat values.")

    return [
        [float(left), float(top)],
        [float(right), float(top)],
        [float(right), float(bottom)],
        [float(left), float(bottom)],
    ]


def _render_image_payload(
    img: ImageData,
    coordinates: list[list],
    src: Any,
):
    """Renders a raster image and builds its Mapbox image payload.

    Args:
        img: The raster image object to render.
        coordinates: Image corner coordinates in longitude and latitude.
        src: The raster reader used to read the image data.

    Returns:
        A dictionary containing the image data URI and map coordinates.
    """
    band_stats = next(iter(src.statistics().values()))
    img.rescale(in_range=((band_stats.min, band_stats.max),))
    # This rescales the image pixel values to the full 0-255 range based on the min and max of the data, # noqa: E501
    # which can help improve contrast when rendering the image. Discussion below
    # https://github.com/developmentseed/titiler/discussions/494

    png_bytes = img.render(img_format="PNG", colormap=cmap.get("viridis"))

    encoded = base64.b64encode(png_bytes).decode("ascii")
    return {
        "image": f"data:image/png;base64,{encoded}",
        "coordinates": coordinates,
    }


# build payloads


@dataclass
class PayloadBuilderParams:
    """Parameters for building map layer payloads.

    Attributes:
        file_path: Absolute path to the map layer file on disk.
        variable: The variable associated with the map layer if from a NetCDF.
        order: The order of the map layer within the file if from a NetCDF.
    """

    file_path: str
    variable: str | None = None
    order: int = 0


def _build_geotiff_image_payload(params: PayloadBuilderParams) -> dict[str, Any]:
    """Read a georeferenced single-band GeoTIFF and render it for mapbox.

    Pixels are warped to Web Mercator (EPSG:3857) so mapbox image placement on
    a Mercator basemap stays spatially consistent. Corner coordinates are then
    transformed back to lon/lat for the mapbox API.

    Returns:
        Payload containing image data URI and map coordinates.
    """
    with Reader(input=params.file_path, options={}) as src:
        dataset = src.dataset
        if dataset is None:
            raise ValueError("GeoTIFF dataset could not be opened.")
        img = src.preview(
            dst_crs=_TARGET_RASTER_RENDER_CRS,
        )
        coordinates = _bounds_to_lonlat_coordinates(
            dataset.bounds,
            src.crs,
        )

        return _render_image_payload(img, coordinates, src)


def _build_netcdf_image_payload(params: PayloadBuilderParams) -> dict[str, Any]:
    """Read data for one timestamp from a NetCDF and render it for mapbox.

    Returns:
        Payload containing image data URI and map coordinates.

    Raises:
        ValueError: If the variable is not specified.
    """
    if params.variable is None:
        raise ValueError("Variable must be specified for NetCDF files.")

    with open_netcdf(params.file_path) as ds:
        data = ds[params.variable]
        timestamp_data = data.isel({"t": params.order})
        timestamp_data = timestamp_data.rio.set_spatial_dims(x_dim="x", y_dim="y")

        with XarrayReader(timestamp_data) as src:
            img = src.preview(
                dst_crs=_TARGET_RASTER_RENDER_CRS,
            )
            coordinates = _bounds_to_lonlat_coordinates(
                src.bounds,
                src.crs,
            )

            return _render_image_payload(img, coordinates, src)


def _build_geojson_payload(params: PayloadBuilderParams) -> list[dict[str, Any]]:
    """Read a GeoJSON file and prepare it to render for mapbox.

    GeoJSON features can be supplied directly to Plotly/Mapbox for rendering. The
    GeoJSON geometry types are mapped to Mapbox layer types (circle, line or fill) which
    is then used for grouping the features.

    Returns:
        Payload consisting of a list of dictionaries, each containing the Mapbox layer
            type and the GeoJSON source data.
    """
    gdf = gpd.read_file(params.file_path)
    gdf = gdf.to_crs(_TARGET_MAPBOX_COORDS_CRS)

    # Map the GeoJSON geometry type to a Mapbox layer type (circle, line or fill)
    layer_types = gdf.geom_type.map(_GEOJSON_TYPE_TO_LAYER)

    layers = []
    for layer_type in layer_types.unique():
        # Get GeoJSON data for the selected layer type only
        layer_gdf = gdf.loc[layer_types == layer_type]

        layers.append(
            {
                "type": layer_type,
                "source": json.loads(layer_gdf.to_json()),  # GeoJSON format for Mapbox
            }
        )

    return layers


_PAYLOAD_BUILDERS: dict[
    FileType, Callable[[PayloadBuilderParams], list[dict[str, Any]] | dict[str, Any]]
] = {
    FileType.GEOTIFF: _build_geotiff_image_payload,
    FileType.NETCDF: _build_netcdf_image_payload,
    FileType.GEOJSON: _build_geojson_payload,
}


@lru_cache(maxsize=32)
def load_payload(
    file_name: str,
    _mtime: float,
    file_type: FileType,
    variable: str | None = None,
    order: int = 0,
) -> list[dict[str, Any]] | dict[str, Any]:
    """Load and cache map layer payload from disk.

    The mtime parameter is not used directly but is part of the cache key,
    allowing the cache to invalidate when files are modified on disk.

    Args:
        file_name: Name of the file to load.
        _mtime: File modification time used to invalidate cache when file
            changes.
        file_type: Whether the file is a NetCDF, GeoTIFF or GeoJSON file.
        variable: The variable associated with the map layer if from a NetCDF.
        order: The order of the map layer within the file if from a NetCDF.

    Returns:
        Payload containing either the image data URI and map coordinates, or GeoJSON
            source data for vector layers.

    Raises:
        ValueError: If the file type is unsupported (i.e. not a GeoTIFF, NetCDF or
            GeoJSON).
    """
    file_path = get_map_layer_path(file_name)
    builder_params = PayloadBuilderParams(
        file_path=file_path,
        variable=variable,
        order=order,
    )

    try:
        builder = _PAYLOAD_BUILDERS[file_type]
    except KeyError:
        raise ValueError(f"Unsupported file type: {file_type}")

    return builder(builder_params)


# build mapbox layers from payloads


def _raster_payload_to_layer(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert the raster payload to a Mapbox layer.

    Args:
        payload: Raster payload containing image data URI and map coordinates.

    Returns:
        List containing a single Mapbox raster layer dictionary.
    """
    return [
        {
            "type": "raster",
            "sourcetype": "image",
            "source": payload["image"],
            "coordinates": payload["coordinates"],
            **_DEFAULT_LAYER_STYLE,
        }
    ]


def _geojson_payload_to_layer(payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert the GeoJSON payload to a Mapbox layer.

    Args:
        payload: GeoJSON payload containing feature data.

    Returns:
        List of Mapbox GeoJSON layer dictionaries.
    """
    return [
        {
            "type": entry["type"],
            "sourcetype": "geojson",
            "source": entry["source"],
            "color": _VECTOR_COLOR,
            "circle": {"radius": _CIRCLE_RADIUS},
            "line": {"width": _LINE_WIDTH},
            **_DEFAULT_LAYER_STYLE,
        }
        for entry in payload
    ]


_PAYLOAD_CONVERTERS: dict[FileType, Callable[[Any], list[dict[str, Any]]]] = {
    FileType.GEOTIFF: _raster_payload_to_layer,
    FileType.NETCDF: _raster_payload_to_layer,
    FileType.GEOJSON: _geojson_payload_to_layer,
}


def _order_vector_layers(layers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order mapbox layers so vector (geojson) layers render above raster layers.

    Layers are sorted so vector layers always appear after raster layers, preserving
    relative order within each group. Without this, the vector layers are obscured
    by the raster data.

    Returns:
        The sorted layers.
    """
    return sorted(layers, key=lambda layer: layer["sourcetype"] == "geojson")


def build_mapbox_layers(layers_raw: list, user: Any) -> list[dict[str, Any]]:
    """Build mapbox layout layers for currently visible spatial layers.

    GeoTIFF, NetCDF and GeoJSON sources are resolved server-side from currently
    authorised MapLayerImport objects and never from client store values.

    Args:
        layers_raw: Trusted spatial layer payload from server-side callback
            state.
        user: Django user used for per-object authorization.

    Returns:
        Mapbox image layer dictionaries for visible and authorized GeoTIFF/NetCDF
            layers, and GeoJSON vector layers.
    """
    map_layers: list[dict[str, Any]] = []
    available_layers = available_map_layers_by_id(user)

    for layer in layers_raw:
        if not layer["visible"]:
            continue

        resolved_layer = available_layers.get(layer["id"])
        if not resolved_layer:
            continue

        file_type = resolved_layer["file_type"]

        try:
            payload = load_payload(
                resolved_layer["file_name"],
                resolved_layer["mtime"],
                file_type,
                resolved_layer.get("variable"),
                resolved_layer.get("order", 0),
            )

        except (OSError, ValueError) as exc:
            logger.warning("Skipping map layer %s: %s", layer["id"], exc)
            continue

        converter = _PAYLOAD_CONVERTERS[file_type]
        map_layers.extend(converter(payload))

    return _order_vector_layers(map_layers)
