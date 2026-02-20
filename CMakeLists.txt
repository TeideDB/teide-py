cmake_minimum_required(VERSION 3.15)
project(teide LANGUAGES C)

set(CMAKE_C_STANDARD 17)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(TEIDE_PORTABLE "Build portable binary (no -march=native)" OFF)

# Source files from vendored C core
file(GLOB_RECURSE TEIDE_SOURCES CONFIGURE_DEPENDS "vendor/teide/src/**/*.c")

# Shared library (for wheel packaging)
add_library(teide SHARED ${TEIDE_SOURCES})
target_include_directories(teide PUBLIC vendor/teide/include PRIVATE vendor/teide/src)

# Compiler flags
if(MSVC)
    set(TEIDE_RELEASE_FLAGS /O2 /DNDEBUG)
else()
    if(TEIDE_PORTABLE)
        set(TEIDE_RELEASE_FLAGS -O3 -mtune=generic -DNDEBUG)
    else()
        set(TEIDE_RELEASE_FLAGS -O3 -march=native -DNDEBUG)
    endif()
endif()

target_compile_options(teide PRIVATE ${TEIDE_RELEASE_FLAGS})

# Platform-specific link libraries
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_link_libraries(teide PUBLIC m pthread)
endif()

# Install for scikit-build wheel packaging
install(TARGETS teide LIBRARY DESTINATION teide)
