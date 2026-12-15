#ifndef QUANTLAB2_C_API_H
#define QUANTLAB2_C_API_H

#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
# if defined(QL2_BUILD_LIBRARY)
#  define QL2_API __declspec(dllexport)
# else
#  define QL2_API __declspec(dllimport)
# endif
# define QL2_CALL __cdecl
#else
# define QL2_API __attribute__((visibility("default")))
# define QL2_CALL
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define QL2_ABI_VERSION 1u
#define QL2_VERSION "2.12.0"

typedef enum ql2_status {
    QL2_OK = 0,
    QL2_INVALID_ARGUMENT = 1,
    QL2_ENGINE_ERROR = 2,
    QL2_ALLOCATION_ERROR = 3,
    QL2_TRANSPORT_ERROR = 4,
    QL2_REMOTE_ERROR = 5,
    QL2_TIMEOUT = 6
} ql2_status;

/* Initialize to {NULL, 0}. UTF-8 result/error; size excludes final NUL.
   Always release through ql2_buffer_free, including an error result. */
typedef struct ql2_buffer {
    char* data;
    size_t size;
} ql2_buffer;

typedef struct ql2_platform ql2_platform;

typedef struct ql2_platform_options {
    uint32_t struct_size;
    uint32_t timeout_ms; /* 1..3600000; applies to each call and startup. */
    const char* python_executable; /* UTF-8 absolute path; Python 3.12+. */
    const char* home; /* UTF-8 absolute path to user-owned QuantLab2 state. */
} ql2_platform_options;

QL2_API uint32_t QL2_CALL ql2_abi_version(void);
QL2_API const char* QL2_CALL ql2_version(void);
QL2_API void QL2_CALL ql2_buffer_free(ql2_buffer* buffer);

/* Exact existing native JSON protocol: {"method":"pricing","params":{...}}.
   All native dispatch methods run in-process, without Python. Requests <=32 MiB.
   Calls are serialized because underlying vendor runtimes share process state. */
QL2_API ql2_status QL2_CALL ql2_evaluate_json(const char* request, size_t size, ql2_buffer* output);

/* Full platform: persistent, hidden Python module host, never a shell command.
   Install the accompanying Python wheel first. API calls use all public Service
   methods exposed by the host. They run with the caller's normal user privileges.
   Do not close a platform concurrently with a call. A timeout terminates its host;
   reopen a new platform. Timeouts do not roll back already committed operations. */
QL2_API ql2_status QL2_CALL ql2_platform_open(const ql2_platform_options* options, ql2_platform** platform, ql2_buffer* error);
QL2_API ql2_status QL2_CALL ql2_platform_call(ql2_platform* platform, const char* method,
    const char* args_json, const char* kwargs_json, ql2_buffer* output);
QL2_API void QL2_CALL ql2_platform_close(ql2_platform* platform);

#ifdef __cplusplus
}
#endif
#endif
