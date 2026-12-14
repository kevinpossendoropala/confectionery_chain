# Build settings for macOS only. setup/common.sh passes this file to every CMake build
# as -DCMAKE_PROJECT_INCLUDE on macOS (never on Linux). CMake runs it right after each
# project() call, so it applies even where a project's CMakeLists overwrites
# CMAKE_CXX_FLAGS (AMPTGenesis does).

# Boost 1.78's boost/functional.hpp (included by boost/multi_array, used by TRENTo and,
# through ROOT, by AMPTGenesis) still names std::unary_function and std::binary_function,
# which libc++ removes in C++17 unless asked to keep them.
add_compile_definitions(_LIBCPP_ENABLE_CXX17_REMOVED_UNARY_BINARY_FUNCTION)

# conda-forge's libc++ 16 headers mark floating-point std::to_chars unavailable for every
# deployment target (ICCING uses it). The binaries link the env's own libc++
# (@rpath/libc++.1.dylib, which has it), not the system one, so these annotations do not
# apply; conda-forge documents turning them off this way.
add_compile_definitions(_LIBCPP_DISABLE_AVAILABILITY)

# With -fopenmp, clang adds an rpath to its OpenMP library, $CONDA_PREFIX/lib, which the
# env's LDFLAGS already put there. dyld refuses to start a program with a duplicate
# LC_RPATH when it was linked against a recent SDK (CCAKE and SMASH:
# "dyld: duplicate LC_RPATH"). The rpath from LDFLAGS stays.
add_link_options($<$<LINK_LANGUAGE:C,CXX>:-fno-openmp-implicit-rpath>)
