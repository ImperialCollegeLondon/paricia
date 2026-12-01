import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings


class TestSaveImportModels(TestCase):
    fixtures = [
        "management_user",
        "variable_unit",
        "variable_variable",
        "formatting_delimiter",
        "formatting_extension",
        "formatting_date",
        "formatting_time",
        "formatting_format",
        "formatting_classification",
        "station_country",
        "station_region",
        "station_ecosystem",
        "station_institution",
        "station_type",
        "station_place",
        "station_basin",
        "station_placebasin",
        "station_station",
    ]

    def setUp(self):
        from formatting.models import Format
        from station.models import TIMEZONES, Station
        from variable.models import Variable

        self.file_format = Format.objects.get(format_id=45)
        self.data_file = str(
            Path(__file__).parent.parent / "test_data/iMHEA_HMT_01_HI_01_raw.csv"
        )
        self.station = Station.objects.get(station_id=8)
        self.station.timezone = TIMEZONES[0][0]
        self.variable = Variable.objects.get(variable_id=1)

    @override_settings(MEDIA_ROOT=Path(__file__).parent.parent / "test_data")
    def test_save_import(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from importing.functions import read_data_to_import
        from importing.models import DataImport

        matrix = read_data_to_import(
            self.data_file, self.file_format, self.station.timezone
        )
        start_date = matrix.loc[0, "date"]
        end_date = matrix.loc[matrix.shape[0] - 1, "date"]

        # Note: This sample file is not used by any functions
        sample_file = SimpleUploadedFile(
            content=b"some data file", name="test_upload.csv"
        )

        DataImport.objects.create(
            owner=self.station.owner,
            station=self.station,
            format=self.file_format,
            start_date=start_date,
            end_date=end_date,
            rawfile=sample_file,
            records=matrix.shape[0],
        )

        retrieved_dit = DataImport.objects.get_queryset()[0]
        self.assertEqual(retrieved_dit.station, self.station)
        self.assertEqual(retrieved_dit.format, self.file_format)

    def test_clean_no_timezone(self):
        from importing.models import DataImport

        self.station.timezone = None
        data_import = DataImport.objects.create(
            owner=self.station.owner,
            station=self.station,
            format=self.file_format,
            rawfile=self.data_file,
        )

        with self.assertRaises(ValidationError) as ctx:
            data_import.clean()

        self.assertEqual("Station must have a timezone set.", ctx.exception.message)

    def test_clean_thingsboard_format_provided(self):
        from formatting.models import Format
        from importing.models import DataImport, ImportOrigin

        # No format required for Thingsboard format
        origin = ImportOrigin.objects.create(origin="Thingsboard")
        data_import = DataImport.objects.create(
            owner=self.station.owner,
            format=self.file_format,
            station=self.station,
            rawfile=self.data_file,
            origin=origin,
        )
        with self.assertRaises(ValidationError) as ctx:
            data_import.clean()

        self.assertEqual(
            "Ensure a Thingsboard-specific format is specified.", ctx.exception.message
        )

        tb_format = Format.objects.create(
            owner=self.variable.owner,
            thingsboard=True,
        )
        data_import = DataImport.objects.create(
            owner=self.station.owner,
            format=tb_format,
            station=self.station,
            rawfile=self.data_file,
            origin=origin,
        )
        data_import.clean()


class TestThingsboardImportMap(TestCase):
    fixtures = [
        "management_user",
        "variable_unit",
        "variable_variable",
        "sensor_type",
        "sensor_brand",
        "station_country",
        "station_region",
        "station_ecosystem",
        "station_institution",
        "station_type",
        "station_place",
        "station_basin",
        "station_placebasin",
        "station_station",
    ]

    def setUp(self):
        from sensor.models import Sensor, SensorBrand, SensorType
        from station.models import Station
        from variable.models import SensorInstallation, Variable

        self.station = Station.objects.get(station_id=8)
        self.variable = Variable.objects.get(variable_id=1)
        self.other_variable = Variable.objects.get(variable_id=2)

        sensor_type = SensorType.objects.get(type_id=1)
        sensor_brand = SensorBrand.objects.get(brand_id=1)
        self.sensor = Sensor.objects.create(
            code="TEST_SENSOR_01",
            sensor_type=sensor_type,
            sensor_brand=sensor_brand,
            owner=self.station.owner,
        )

        self.sensor_installation = SensorInstallation.objects.create(
            variable=self.variable,
            station=self.station,
            sensor=self.sensor,
            start_date="2020-01-01",
            owner=self.station.owner,
        )

    def test_create_thingsboard_import_map(self):
        from importing.models import ThingsboardImportMap

        mapping = ThingsboardImportMap.objects.create(
            tb_variable="Test Variable",
            variable=self.variable,
            tb_device_name="tb-device-001",
            station=self.station,
            owner=self.station.owner,
        )

        retrieved = ThingsboardImportMap.objects.get(pk=mapping.pk)
        self.assertEqual(retrieved.tb_variable, "Test Variable")
        self.assertEqual(retrieved.variable, self.variable)
        self.assertEqual(retrieved.tb_device_name, "tb-device-001")
        self.assertEqual(retrieved.station, self.station)

    def test_str(self):
        from importing.models import ThingsboardImportMap

        mapping = ThingsboardImportMap(
            tb_variable="Test Variable",
            variable=self.variable,
            tb_device_name="tb-device-001",
            station=self.station,
            owner=self.station.owner,
        )

        self.assertEqual(
            str(mapping),
            f"tb-device-001 -> {self.station}: Test Variable -> {self.variable}",
        )

    def test_clean_valid_variable(self):
        from importing.models import ThingsboardImportMap

        mapping = ThingsboardImportMap(
            tb_variable="Valid Variable",
            variable=self.variable,
            tb_device_name="tb-device-002",
            station=self.station,
            owner=self.station.owner,
        )
        # Should not raise any errors
        mapping.clean()

    def test_clean_invalid_variable(self):
        from importing.models import ThingsboardImportMap

        mapping = ThingsboardImportMap(
            tb_variable="Invalid Variable",
            variable=self.other_variable,
            tb_device_name="tb-device-003",
            station=self.station,
            owner=self.station.owner,
        )
        with self.assertRaises(ValidationError) as ctx:
            mapping.clean()

        self.assertIn("variable", ctx.exception.message_dict)


class TestImportOrigin(TestCase):
    def test_get_default(self):
        from importing.models import ImportOrigin

        result = ImportOrigin.get_default()
        assert ImportOrigin.objects.get(pk=result).origin == "file"


@override_settings(MEDIA_ROOT=Path(__file__).parent.parent / "test_data")
class TestMapLayerImport(TestCase):
    fixtures = ["management_user"]

    def setUp(self):
        from django.contrib.auth import get_user_model

        self.user = get_user_model().objects.get(username="default")

    @staticmethod
    def _make_valid_geotiff_bytes() -> bytes:
        """Return bytes of a minimal single-band GeoTIFF with valid EPSG:4326 CRS."""
        import io

        import numpy as np
        import rasterio
        from rasterio.crs import CRS
        from rasterio.transform import from_bounds

        buf = io.BytesIO()
        transform = from_bounds(-10, -10, 10, 10, width=4, height=4)
        with rasterio.open(
            buf,
            "w",
            driver="GTiff",
            height=4,
            width=4,
            count=1,
            dtype=np.uint8,
            crs=CRS.from_epsg(4326),
            transform=transform,
        ) as dst:
            dst.write(np.zeros((1, 4, 4), dtype=np.uint8))
        return buf.getvalue()

    def _make_layer(self, filename, content=None):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from importing.models import MapLayerImport

        if content is None:
            content = self._make_valid_geotiff_bytes()

        return MapLayerImport(
            owner=self.user,
            name="Test Layer",
            file=SimpleUploadedFile(filename, content, content_type="image/tiff"),
        )

    @staticmethod
    def _load_test_netcdf_bytes() -> bytes:
        test_netcdf_file = Path(__file__).parent.parent / "test_data/test_layer.nc"

        return test_netcdf_file.read_bytes()

    def _make_nc_layer(self, filename, variable, content=None):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from importing.models import MapLayerImport

        if content is None:
            content = self._load_test_netcdf_bytes()

        return MapLayerImport(
            owner=self.user,
            name="Test Layer",
            variable=variable,
            file=SimpleUploadedFile(
                filename, content, content_type="application/netcdf"
            ),
        )

    @staticmethod
    def _load_test_geojson_bytes() -> bytes:
        test_geojson_file = (
            Path(__file__).parent.parent / "test_data/test_layer.geojson"
        )

        return test_geojson_file.read_bytes()

    def _make_geojson_layer(self, filename, content=None):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from importing.models import MapLayerImport

        if content is None:
            content = self._load_test_geojson_bytes()

        return MapLayerImport(
            owner=self.user,
            name="Test Layer",
            file=SimpleUploadedFile(
                filename, content, content_type="application/geo+json"
            ),
        )

    def test_str(self):
        from importing.models import MapLayerImport

        map_layer = MapLayerImport(name="Test Layer", description="A test layer.")
        self.assertEqual(str(map_layer), "Test Layer")

    def test_valid_tif_extension_passes(self):
        self._make_layer("layer.tif").full_clean()

    def test_valid_tiff_extension_passes(self):
        self._make_layer("layer.tiff").full_clean()

    def test_invalid_extension_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            self._make_layer("layer.png").full_clean()
        self.assertIn("file", ctx.exception.message_dict)

    def test_oversized_file_raises(self):
        from unittest.mock import patch

        oversized = b"x" * (1 * 1024 * 1024 + 1)
        with patch("importing.utils.MAX_FILE_SIZE", 1):
            with self.assertRaises(ValidationError) as ctx:
                self._make_layer("layer.tif", oversized).full_clean()
        self.assertIn("file", ctx.exception.message_dict)

    def test_invalid_geotiff_content_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            self._make_layer("layer.tif", b"not a real tiff").full_clean()
        self.assertIn("file", ctx.exception.message_dict)

    def test_geotiff_without_crs_raises(self):
        import io

        import numpy as np
        import rasterio
        from rasterio.transform import from_bounds

        buf = io.BytesIO()
        transform = from_bounds(-10, -10, 10, 10, width=4, height=4)
        with rasterio.open(
            buf,
            "w",
            driver="GTiff",
            height=4,
            width=4,
            count=1,
            dtype=np.uint8,
            transform=transform,
        ) as dst:
            dst.write(np.zeros((1, 4, 4), dtype=np.uint8))

        with self.assertRaises(ValidationError) as ctx:
            self._make_layer("layer.tif", buf.getvalue()).full_clean()
        self.assertIn("file", ctx.exception.message_dict)

    def test_valid_netcdf_extension_passes(self):
        self._make_nc_layer("layer.nc", "value").full_clean()

    def test_timestamps_field_populated(self):
        layer = self._make_nc_layer("layer.nc", "value")
        # No timestamps read
        self.assertIsNone(layer.timestamps)

        # Timestamps field populated
        layer.full_clean()
        self.assertEqual(layer.timestamps, ["01-01-2026", "02-01-2026"])

    @patch(
        "importing.models.pd.to_datetime", side_effect=ValueError("Invalid timestamp")
    )
    def test_unreadable_timestamps_raises(self, mock_to_datetime):
        layer = self._make_nc_layer("layer.nc", "value")
        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "Could not read timestamps for variable 'value': Invalid timestamp",
            ctx.exception.message_dict["variable"][0],
        )

    def test_missing_variable_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            self._make_nc_layer("layer.nc", None).full_clean()
        self.assertIn("variable", ctx.exception.message_dict)
        self.assertEqual(
            "Variable is required for NetCDF files.",
            ctx.exception.message_dict["variable"][0],
        )

    def test_variable_for_non_netcdf_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            # Provide variable but use tif extension
            self._make_nc_layer("layer.tif", variable="value").full_clean()
        self.assertIn("variable", ctx.exception.message_dict)
        self.assertEqual(
            "Variable is only supported by NetCDF files.",
            ctx.exception.message_dict["variable"][0],
        )

    def test_incorrect_variable_raises(self):
        with self.assertRaises(ValidationError) as ctx:
            self._make_nc_layer("layer.nc", "incorrect_var").full_clean()
        self.assertIn("variable", ctx.exception.message_dict)
        self.assertEqual(
            "Variable 'incorrect_var' not found in NetCDF file.",
            ctx.exception.message_dict["variable"][0],
        )

    @patch("importing.models.xr.open_dataset")
    def test_no_data_for_variable(self, mock_open_dataset):
        mock_data = MagicMock(dims=("y", "x"), size=0)
        mock_dataset = {"temp": mock_data}
        mock_open_dataset.return_value.__enter__.return_value = mock_dataset

        layer = self._make_nc_layer("layer.nc", "temp")
        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "No data found for variable 'temp' in NetCDF file.",
            ctx.exception.message_dict["variable"][0],
        )

    @patch("importing.models.xr.open_dataset")
    def test_missing_temporal_dimension(self, mock_open_dataset):
        mock_data = MagicMock(dims=("y", "x"), size=4)
        mock_dataset = {"temp": mock_data}
        mock_open_dataset.return_value.__enter__.return_value = mock_dataset

        layer = self._make_nc_layer("layer.nc", "temp")
        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "Variable 'temp' must have a temporal dimension named 't'.",
            ctx.exception.message_dict["variable"][0],
        )

    @patch("importing.models.xr.open_dataset")
    def test_missing_spatial_dimension(self, mock_open_dataset):
        mock_data = MagicMock(dims=("y", "t"), size=4)
        mock_dataset = {"temp": mock_data}
        mock_open_dataset.return_value.__enter__.return_value = mock_dataset

        layer = self._make_nc_layer("layer.nc", "temp")
        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "Variable 'temp' must have 'x' and 'y' spatial dimensions.",
            ctx.exception.message_dict["variable"][0],
        )

    def test_valid_geojson_extension_passes(self):
        self._make_geojson_layer("layer.geojson").full_clean()

    def test_invalid_geojson_content_raises(self):
        invalid_geojson_data = {"not": "a valid geojson"}
        content = json.dumps(invalid_geojson_data).encode("utf-8")
        layer = self._make_geojson_layer("layer.geojson", content=content)

        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertIn(
            "Could not read GeoJSON file:",
            ctx.exception.message_dict["file"][0],
        )

    def test_geojson_with_no_features_raises(self):
        invalid_geojson_data = {"type": "FeatureCollection", "features": []}
        content = json.dumps(invalid_geojson_data).encode("utf-8")
        layer = self._make_geojson_layer("layer.geojson", content=content)

        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "GeoJSON file has no features.",
            ctx.exception.message_dict["file"][0],
        )

    def test_geojson_with_geometry_no_coordinates_raises(self):
        invalid_geojson_data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {},
                    "geometry": {"type": "Point", "coordinates": []},
                }
            ],
        }
        content = json.dumps(invalid_geojson_data).encode("utf-8")
        layer = self._make_geojson_layer("layer.geojson", content=content)

        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "Feature 0 has no coordinates.",
            ctx.exception.message_dict["file"][0],
        )

    def test_geojson_with_none_geometry_raises(self):
        invalid_geojson_data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {},
                    "geometry": None,
                }
            ],
        }
        content = json.dumps(invalid_geojson_data).encode("utf-8")
        layer = self._make_geojson_layer("layer.geojson", content=content)

        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "Feature 0 has no coordinates.",
            ctx.exception.message_dict["file"][0],
        )

    def test_geojson_with_invalid_geometry_type_raises(self):
        invalid_geojson_data = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {},
                    "geometry": {
                        "type": "GeometryCollection",
                        "geometries": [
                            {
                                "type": "Point",
                                "coordinates": [-0.1234, 51.86],
                            }
                        ],
                    },
                }
            ],
        }
        content = json.dumps(invalid_geojson_data).encode("utf-8")
        layer = self._make_geojson_layer("layer.geojson", content=content)

        with self.assertRaises(ValidationError) as ctx:
            layer.full_clean()
        self.assertEqual(
            "Feature 0 has unsupported geometry type 'GeometryCollection'.",
            ctx.exception.message_dict["file"][0],
        )
