@echo off
setlocal

set "IMAGE_TAG=%~1"
if not defined IMAGE_TAG set "IMAGE_TAG=qgc-android-builder:latest"
if "%~1"=="-h" goto :usage
if "%~1"=="--help" goto :usage

echo [build-image-gst1.26.9] Docker command: docker build --tag "%IMAGE_TAG%" --build-arg GST_VERSION=1.26.9 --build-arg NDK_VERSION=25.2.9519653 --file "%~dp0Dockerfile" "%~dp0."
docker build --tag "%IMAGE_TAG%" --build-arg GST_VERSION=1.26.9 --build-arg NDK_VERSION=25.2.9519653 --file "%~dp0Dockerfile" "%~dp0."
exit /b %ERRORLEVEL%

:usage
echo Usage: %~nx0 [IMAGE_TAG]
echo.
echo Builds an image with GStreamer 1.26.9 and NDK 25.2.9519653.
echo IMAGE_TAG defaults to qgc-android-builder:latest.
exit /b 0
