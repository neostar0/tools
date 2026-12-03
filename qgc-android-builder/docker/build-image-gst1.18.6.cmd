@echo off
setlocal

set "IMAGE_TAG=%~1"
if not defined IMAGE_TAG set "IMAGE_TAG=qgc-android-builder:gst1.18.6"
if "%~1"=="-h" goto :usage
if "%~1"=="--help" goto :usage

echo [build-image-gst1.18.6] Docker command: docker build --tag "%IMAGE_TAG%" --build-arg GST_VERSION=1.18.6 --build-arg NDK_VERSION=21.4.7075529 --file "%~dp0Dockerfile" "%~dp0."
docker build --tag "%IMAGE_TAG%" --build-arg GST_VERSION=1.18.6 --build-arg NDK_VERSION=21.4.7075529 --file "%~dp0Dockerfile" "%~dp0."
exit /b %ERRORLEVEL%

:usage
echo Usage: %~nx0 [IMAGE_TAG]
echo.
echo Builds an image with GStreamer 1.18.6 and NDK 21.4.7075529.
echo IMAGE_TAG defaults to qgc-android-builder:gst1.18.6.
exit /b 0
