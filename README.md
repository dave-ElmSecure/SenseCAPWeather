# WeatherStation
SenseCap Weatherstation App

## Project Purpose

This project will create a multi platform application that will pull weather data from the SenseCap Portal located [here](https://sensecap.seeed.cc/portal/) and display it.

Supported platforms will include:

1.  Apache Web Server (MAcOS and RaspberryPi),
2.  A stand alone application running on MacOS and RaspberryPi, and
3.  A Swift app running on iOS for both iPhone and iPad.
  
Initial development will only be for the Apache implementation.  Other platforms will be implemented at a later date.

The Apache implementation will be stored in the apache subdirectory.

# Requirements

*   Raw data will be pulled from the SenseCAP portal using the SenseCAP HTTP API's
*   Data will be displayed in json format
*   All HTTP APIs specified [here](https://sensecap-docs.seeed.cc/device_data.html) will be implemented.
*   An application ID and API Key will be stored in a config file.

## Relevant Specifications

Documentation for the SenseCAP API's are located [here](https://sensecap-docs.seeed.cc/introduction.html)
