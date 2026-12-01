<!-- markdownlint-disable MD041 -->
<!-- markdownlint-disable MD045 -->
[![](https://img.shields.io/website?url=https%3A%2F%2Fimperialcollegelondon.github.io%2Fparicia%2F&label=Docs)](https://imperialcollegelondon.github.io/paricia/)
[![](https://img.shields.io/website?url=https%3A%2F%2Fdata.riverflow.io%2F&label=Paricia%20Live)](https://data.riverflow.io/)
[![](https://img.shields.io/github/license/ImperialCollegeLondon/paricia)](https://raw.githubusercontent.com/ImperialCollegeLondon/paricia/main/LICENSE)
[![](https://github.com/ImperialCollegeLondon/paricia/actions/workflows/ci.yml/badge.svg)](https://github.com/ImperialCollegeLondon/paricia/actions/workflows/ci.yml)
[![](https://results.pre-commit.ci/badge/github/ImperialCollegeLondon/paricia/main.svg)](https://results.pre-commit.ci/latest/github/ImperialCollegeLondon/paricia/main)
[![](https://img.shields.io/github/v/release/imperialcollegelondon/paricia)](https://github.com/ImperialCollegeLondon/paricia/releases)

# Paricia

Paricia is a **hydroclimatic data management system**. Originally focused on managing data from stations in the Andes region, it has recently generalized to be able to ingest data from **anywhere in the world**.

A live version of the tool can be found in:

[![](https://img.shields.io/website?url=https%3A%2F%2Fdata.riverflow.io%2F&label=Access%20Paricia)](https://data.riverflow.io/)

## Features

Paricia is a [Django](https://www.djangoproject.com/) web application that provides a platform for users to validate and visualize their data. It is designed to be flexible, supporting any type of numerical measurement imported from a user-defined data format, together with metadata about the sensor, station and its location.

Measurements are stored in [TimescaleDB](https://www.tigerdata.com/timescaledb), a PostgreSQL extension for time-series data. The interactive map and plots are built using [Plotly Dash](https://dash.plotly.com/).

### Explore and visualize stations

Paricia's landing page provides an interactive map of hydroclimatic monitoring stations. Users can customize the base map and choose which stations they want to display. The map also supports the visualization of user-provided spatial data.

### Import and validate data

Users can configure the format of their data files for import, including parameters such as delimiters and column mappings. This allows files to be imported without the need for extensive preprocessing. Paricia then manages the data processing and provides a status log, enabling users to monitor progress and flagging any errors.

Data can also be imported from a ThingsBoard instance, by mapping the ThingsBoard device and variable names to their corresponding names in Paricia.

Paricia's validation tool identifies suspicious measurements, such as data gaps and values outside the expected range. Users can then review these flagged entries, choosing to edit individual values or remove them from the validated dataset.

Paricia's validation tool helps users review imported measurements, flagging potential data quality issues such as gaps or values outside the expected range. Users can edit or remove individual measurements so that they are excluded from the validated dataset.

> **Note**: Users can set permissions for their data, controlling whether it is private or publicly visible.

### Access data programmatically

Paricia provides a REST API that allows users to import data programmatically, check the status of imports, and download measurements. An OpenAPI schema is available alongside interactive Swagger UI documentation.

## Project background and acknowledgements

Paricia is developed at [Imperial College London](https://www.imperial.ac.uk/) by the Research Software Engineering team within the Research Computing Group. The project is coordinated by [Prof. Wouter Buytaert](https://www.imperial.ac.uk/people/w.buytaert), who leads a group in the Civil Engineering Department and that focus on the impact of environmental change on the water cycle and its consequences for managing water resources. This work involves gathering and processing time-series data like water level, flow and temperature from various monitoring stations based in mountainous areas such as the Andes and Himalayas.

The code was originally based on the SEDC platform developed by the [Fondo para la Proteccion del Agua (FONAG)](https://www.fonag.org.ec/web/) and the [Empresa Pública Metropolitana de Agua Potable Y Saneamiento de Quito (EPMAPS)](https://www.aguaquito.gob.ec/home/), Ecuador. We are grateful to these institutes for sharing their code to use as a starting point for Paricia:
