cmake_minimum_required(VERSION 3.20)
project(QuantLab2 VERSION 2.11.0 LANGUAGES C CXX)

set(QL_DEPS_DIR "${CMAKE_SOURCE_DIR}/build/cpp-deps" CACHE PATH "C++20 dependencies root")

# Static TA-Lib C library
set(TALIB_SRC_DIR "${QL_DEPS_DIR}/ta-lib/ta-lib-0.6.4")
if(EXISTS "${TALIB_SRC_DIR}/CMakeLists.txt")
  set(TA_BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
  set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
  add_subdirectory("${TALIB_SRC_DIR}" "${CMAKE_BINARY_DIR}/ta-lib-build" EXCLUDE_FROM_ALL)
endif()

add_executable(quantlab-core core/main.cpp)
target_compile_features(quantlab-core PRIVATE cxx_std_20)
target_compile_definitions(quantlab-core PRIVATE BOOST_MATH_STANDALONE)
target_include_directories(quantlab-core PRIVATE
  "${QL_DEPS_DIR}/eigen/eigen-3.4.0"
  "${QL_DEPS_DIR}/boost_math/math-boost-1.87.0/include"
  "${TALIB_SRC_DIR}/include"
  "${QL_DEPS_DIR}/opencv/opencv/build/include"
  "${QL_DEPS_DIR}/lightgbm/include"
  "${QL_DEPS_DIR}/onnxruntime/onnxruntime-win-x64-1.32.0/include"
)

if(MSVC)
  target_compile_options(quantlab-core PRIVATE /W3 /permissive- /EHsc /bigobj /openmp /arch:AVX2 /utf-8)
  set_property(TARGET quantlab-core PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>DLL")
  target_link_libraries(quantlab-core PRIVATE
    "${QL_DEPS_DIR}/opencv/opencv/build/x64/vc16/lib/opencv_world4120.lib"
    d3d11 dxgi d3dcompiler
  )
  if(TARGET ta-lib-static)
    target_link_libraries(quantlab-core PRIVATE ta-lib-static)
  elseif(TARGET ta_lib_static)
    target_link_libraries(quantlab-core PRIVATE ta_lib_static)
  endif()
else()
  target_compile_options(quantlab-core PRIVATE -Wall -Wextra)
endif()
set_target_properties(quantlab-core PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}")
