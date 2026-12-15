#include "quantlab2/quantlab2.h"
#include <condition_variable>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <memory>
#include <mutex>
#include <thread>

// Compile the existing implementation once; only the CLI entry point is omitted.
#define QL2_NO_MAIN
#include "../../../core/main.cpp"

namespace {
constexpr size_t native_limit=32u*1024u*1024u;
constexpr size_t platform_request_limit=128u*1024u*1024u;
constexpr size_t platform_response_limit=256u*1024u*1024u;
constexpr const char* protocol="quantlab2.sdk.v1";
std::mutex native_mutex;

bool empty_output(ql2_buffer* output) {
    return output && !output->data && output->size==0;
}

ql2_status write_output(ql2_buffer* output, const std::string& value, ql2_status status=QL2_OK) {
    auto* memory=static_cast<char*>(std::malloc(value.size()+1));
    if(!memory) return QL2_ALLOCATION_ERROR;
    std::memcpy(memory,value.data(),value.size());
    memory[value.size()]='\0';
    output->data=memory;
    output->size=value.size();
    return status;
}

ql2_status failure(ql2_buffer* output, const char* message, ql2_status status) noexcept {
    try {
        if(!empty_output(output)) return QL2_INVALID_ARGUMENT;
        auto error=Value::object();
        error["error"]=message;
        return write_output(output,json::dump(error),status);
    } catch(...) { return QL2_ALLOCATION_ERROR; }
}

struct Handle {
    HANDLE value=nullptr;
    Handle()=default;
    explicit Handle(HANDLE h):value(h) {}
    ~Handle() { reset(); }
    Handle(const Handle&)=delete;
    Handle& operator=(const Handle&)=delete;
    HANDLE release() { auto result=value; value=nullptr; return result; }
    void reset(HANDLE h=nullptr) { if(value && value!=INVALID_HANDLE_VALUE) CloseHandle(value); value=h; }
};

std::wstring widen(const char* value) {
    require(value && *value,"A nonempty UTF-8 path is required");
    int count=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,value,-1,nullptr,0);
    require(count>0,"Path must be valid UTF-8");
    std::wstring output(static_cast<size_t>(count),L'\0');
    require(MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,value,-1,output.data(),count)>0,"Path must be valid UTF-8");
    output.resize(static_cast<size_t>(count)-1);
    return output;
}

std::wstring command_argument(const std::wstring& value) {
    std::wstring output=L"\"";
    size_t slashes=0;
    for(wchar_t c:value) {
        if(c==L'\\') { ++slashes; continue; }
        output.append(c==L'"' ? slashes*2+1 : slashes,L'\\');
        slashes=0;
        output+=c;
    }
    output.append(slashes*2,L'\\');
    output+=L'"';
    return output;
}

void prepare_runtime() {
    static std::once_flag initialized;
    std::call_once(initialized,[] {
        (void)ql_hw::current_budget();
        HMODULE module=nullptr;
        require(GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCWSTR>(&ql2_version),&module)!=0,"Cannot locate the QuantLab2 library");
        std::vector<wchar_t> path(32768);
        auto length=GetModuleFileNameW(module,path.data(),static_cast<DWORD>(path.size()));
        require(length>0 && length<path.size(),"Cannot locate the QuantLab2 runtime directory");
        auto directory=std::filesystem::path(std::wstring(path.data(),length)).parent_path();
        // Keep vendor modules loaded: their process-wide API objects retain pointers.
        // Absolute DLL paths avoid modifying the application's global search policy.
        for(const auto* name:{L"lib_lightgbm.dll",L"onnxruntime.dll"}) {
            auto location=directory/name;
            require(LoadLibraryExW(location.c_str(),nullptr,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)!=nullptr,
                "A packaged ML runtime DLL is missing or cannot be loaded beside quantlab2.dll");
        }
    });
}
}

struct ql2_platform {
    Handle process;
    Handle input;
    Handle output;
    uint32_t timeout_ms=120000;
    uint64_t next_id=1;
    bool alive=true;
    std::mutex mutex;
    ~ql2_platform() {
        input.reset();
        if(process.value && WaitForSingleObject(process.value,2000)==WAIT_TIMEOUT) {
            TerminateProcess(process.value,1);
            WaitForSingleObject(process.value,2000);
        }
    }
};

namespace {
struct Exchange {
    std::mutex mutex;
    std::condition_variable condition;
    bool done=false;
    ql2_status status=QL2_OK;
    std::string response;
};

std::string compact_json(const char* source) {
    std::string result;
    bool quoted=false, escaped=false;
    for(const char* p=source;*p;++p) {
        char c=*p;
        if(quoted) {
            result+=c;
            if(escaped) escaped=false;
            else if(c=='\\') escaped=true;
            else if(c=='"') quoted=false;
        } else if(c=='"') { quoted=true; result+=c; }
        else if(c!=' ' && c!='\r' && c!='\n' && c!='\t') result+=c;
    }
    return result;
}

ql2_status exchange(ql2_platform& platform, const std::string& request, std::string& response) {
    Exchange state;
    std::thread worker([&] {
        try {
            size_t offset=0;
            while(offset<request.size()) {
                DWORD written=0;
                auto count=static_cast<DWORD>(std::min<size_t>(65536,request.size()-offset));
                if(!WriteFile(platform.input.value,request.data()+offset,count,&written,nullptr) || written==0) {
                    state.status=QL2_TRANSPORT_ERROR;
                    break;
                }
                offset+=written;
            }
            char block[65536];
            while(state.status==QL2_OK) {
                DWORD received=0;
                if(!ReadFile(platform.output.value,block,sizeof(block),&received,nullptr) || received==0) {
                    state.status=QL2_TRANSPORT_ERROR;
                    break;
                }
                state.response.append(block,received);
                if(state.response.size()>platform_response_limit) { state.status=QL2_TRANSPORT_ERROR; break; }
                auto newline=state.response.find('\n');
                if(newline!=std::string::npos) {
                    if(newline+1!=state.response.size()) state.status=QL2_TRANSPORT_ERROR;
                    state.response.resize(newline);
                    break;
                }
            }
        } catch(...) { state.status=QL2_TRANSPORT_ERROR; }
        {
            std::lock_guard<std::mutex> lock(state.mutex);
            state.done=true;
        }
        state.condition.notify_one();
    });
    bool finished;
    {
        std::unique_lock<std::mutex> lock(state.mutex);
        finished=state.condition.wait_for(lock,std::chrono::milliseconds(platform.timeout_ms),[&]{return state.done;});
    }
    if(!finished) {
        platform.alive=false;
        TerminateProcess(platform.process.value,1);
        CancelSynchronousIo(worker.native_handle());
    }
    worker.join();
    if(!finished) return QL2_TIMEOUT;
    if(state.status!=QL2_OK) platform.alive=false;
    response=std::move(state.response);
    return state.status;
}

ql2_status platform_call(ql2_platform& platform, const char* method, const char* args_json, const char* kwargs_json, ql2_buffer* output) {
    require(method && *method && std::strlen(method)<=256,"A bounded platform method name is required");
    require(args_json && kwargs_json,"Platform arguments must be JSON");
    require(std::strlen(args_json)<=platform_request_limit && std::strlen(kwargs_json)<=platform_request_limit,"Platform request exceeds 128 MiB");
    auto args=json::Parser{std::string(args_json)}.parse();
    auto kwargs=json::Parser{std::string(kwargs_json)}.parse();
    require(args.kind==Value::Array && kwargs.kind==Value::Object,"Platform args must be an array and kwargs an object");
    std::lock_guard<std::mutex> lock(platform.mutex);
    require(platform.alive,"The platform host is closed; create a new PlatformClient");
    require(platform.next_id<9007199254740992ULL,"Platform request IDs exhausted; open a new client");
    auto request=Value::object();
    request["protocol"]=protocol;
    request["id"]=static_cast<double>(platform.next_id++);
    request["method"]=method;
    auto line=json::dump(request);
    line.pop_back();
    // Preserve caller number tokens exactly; the native engine's floating-point
    // JSON value type must not round platform integer identifiers or clocks.
    line+=",\"args\":"+compact_json(args_json)+",\"kwargs\":"+compact_json(kwargs_json)+"}";
    require(line.size()<=platform_request_limit,"Platform request exceeds 128 MiB");
    line+='\n';
    std::string raw_response;
    auto status=exchange(platform,line,raw_response);
    if(status==QL2_TIMEOUT) return failure(output,"Platform request timed out; host terminated. Already committed changes are not rolled back.",status);
    if(status!=QL2_OK) return failure(output,"Platform host closed or returned an invalid/oversized response",status);
    auto response=json::Parser{raw_response}.parse();
    require(response.kind==Value::Object && response.has("protocol") && response.at("protocol").kind==Value::String && response.at("protocol").s==protocol,
        "Platform response has the wrong protocol");
    require(response.has("id") && response.at("id").kind==Value::Number && response.at("id").n==request.at("id").n,"Platform response ID does not match its request");
    require(response.has("ok") && response.at("ok").kind==Value::Bool,"Platform response has no status");
    if(!response.at("ok").b) {
        require(response.has("error"),"Platform response has no error");
        return write_output(output,json::dump(response.at("error")),QL2_REMOTE_ERROR);
    }
    require(response.has("result"),"Platform response has no result");
    return write_output(output,json::dump(response.at("result")));
}

std::unique_ptr<ql2_platform> launch(const ql2_platform_options& options) {
    auto python=widen(options.python_executable), home=widen(options.home);
    require(std::filesystem::path(python).is_absolute() && std::filesystem::path(home).is_absolute(),"Python executable and user home must be absolute paths");
    SECURITY_ATTRIBUTES security{sizeof(SECURITY_ATTRIBUTES),nullptr,TRUE};
    Handle child_input,parent_input,parent_output,child_output,child_error;
    require(CreatePipe(&child_input.value,&parent_input.value,&security,0)!=0,"Cannot create platform input pipe");
    require(CreatePipe(&parent_output.value,&child_output.value,&security,0)!=0,"Cannot create platform output pipe");
    require(SetHandleInformation(parent_input.value,HANDLE_FLAG_INHERIT,0)!=0 && SetHandleInformation(parent_output.value,HANDLE_FLAG_INHERIT,0)!=0,"Cannot isolate platform pipe handles");
    auto stderr_handle=GetStdHandle(STD_ERROR_HANDLE);
    if(!stderr_handle || stderr_handle==INVALID_HANDLE_VALUE || !DuplicateHandle(GetCurrentProcess(),stderr_handle,GetCurrentProcess(),&child_error.value,0,TRUE,DUPLICATE_SAME_ACCESS))
        child_error.reset(CreateFileW(L"NUL",GENERIC_WRITE,FILE_SHARE_READ|FILE_SHARE_WRITE,&security,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr));
    require(child_error.value && child_error.value!=INVALID_HANDLE_VALUE,"Cannot create platform error stream");
    SIZE_T attributes_size=0;
    InitializeProcThreadAttributeList(nullptr,1,0,&attributes_size);
    std::vector<unsigned char> attributes(attributes_size);
    auto* list=reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(attributes.data());
    require(InitializeProcThreadAttributeList(list,1,0,&attributes_size)!=0,"Cannot isolate child process handles");
    struct AttributeCleanup { LPPROC_THREAD_ATTRIBUTE_LIST value; ~AttributeCleanup(){DeleteProcThreadAttributeList(value);} } cleanup{list};
    HANDLE handles[]={child_input.value,child_output.value,child_error.value};
    require(UpdateProcThreadAttribute(list,0,PROC_THREAD_ATTRIBUTE_HANDLE_LIST,handles,sizeof(handles),nullptr,nullptr)!=0,"Cannot select child process handles");
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb=sizeof(startup);
    startup.StartupInfo.dwFlags=STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput=child_input.value;
    startup.StartupInfo.hStdOutput=child_output.value;
    startup.StartupInfo.hStdError=child_error.value;
    startup.lpAttributeList=list;
    auto command=command_argument(python)+L" -u -m quantlab.sdk_host --home "+command_argument(home);
    PROCESS_INFORMATION process{};
    require(CreateProcessW(python.c_str(),command.data(),nullptr,nullptr,TRUE,CREATE_NO_WINDOW|EXTENDED_STARTUPINFO_PRESENT,nullptr,nullptr,&startup.StartupInfo,&process)!=0,"Cannot start the Python platform host; check the executable path and wheel installation");
    Handle thread(process.hThread);
    auto platform=std::make_unique<ql2_platform>();
    platform->process.reset(process.hProcess);
    platform->input.reset(parent_input.release());
    platform->output.reset(parent_output.release());
    platform->timeout_ms=options.timeout_ms;
    return platform;
}
}

extern "C" {
uint32_t QL2_CALL ql2_abi_version(void) { return QL2_ABI_VERSION; }
const char* QL2_CALL ql2_version(void) { return QL2_VERSION; }
void QL2_CALL ql2_buffer_free(ql2_buffer* buffer) {
    if(buffer) { std::free(buffer->data); buffer->data=nullptr; buffer->size=0; }
}

ql2_status QL2_CALL ql2_evaluate_json(const char* request, size_t size, ql2_buffer* output) {
    if(!empty_output(output)) return QL2_INVALID_ARGUMENT;
    try {
        require(request && size>0 && size<=native_limit,"Native request must contain 1 to 32 MiB of JSON");
        std::lock_guard<std::mutex> lock(native_mutex);
        prepare_runtime();
        auto input=std::string(request,size);
        auto result=dispatch_request(json::Parser{input}.parse());
        return write_output(output,json::dump(result));
    } catch(const std::bad_alloc&) { return failure(output,"Native request ran out of memory",QL2_ALLOCATION_ERROR); }
      catch(const std::invalid_argument& error) { return failure(output,error.what(),QL2_INVALID_ARGUMENT); }
      catch(const std::exception& error) { return failure(output,error.what(),QL2_ENGINE_ERROR); }
      catch(...) { return failure(output,"Unknown native engine failure",QL2_ENGINE_ERROR); }
}

ql2_status QL2_CALL ql2_platform_open(const ql2_platform_options* options, ql2_platform** platform, ql2_buffer* error) {
    if(!empty_output(error) || !platform || *platform) return QL2_INVALID_ARGUMENT;
    try {
        require(options && options->struct_size==sizeof(ql2_platform_options),"Unsupported platform options structure");
        require(options->timeout_ms>=1 && options->timeout_ms<=3600000,"Platform timeout must be 1 to 3600000 milliseconds");
        auto instance=launch(*options);
        ql2_buffer handshake{nullptr,0};
        auto status=platform_call(*instance,"sdk.capabilities","[]","{}",&handshake);
        if(status!=QL2_OK) { *error=handshake; return status; }
        std::string capabilities(handshake.data,handshake.size);
        ql2_buffer_free(&handshake);
        auto description=json::Parser{capabilities}.parse();
        require(description.kind==Value::Object && string(description,"protocol","")==protocol,"Platform host capabilities have the wrong protocol");
        *platform=instance.release();
        return QL2_OK;
    } catch(const std::bad_alloc&) { return failure(error,"Platform startup ran out of memory",QL2_ALLOCATION_ERROR); }
      catch(const std::exception& exception) { return failure(error,exception.what(),QL2_TRANSPORT_ERROR); }
      catch(...) { return failure(error,"Unknown platform startup failure",QL2_TRANSPORT_ERROR); }
}

ql2_status QL2_CALL ql2_platform_call(ql2_platform* platform, const char* method, const char* args_json, const char* kwargs_json, ql2_buffer* output) {
    if(!empty_output(output)) return QL2_INVALID_ARGUMENT;
    try {
        require(platform!=nullptr,"Platform client is not open");
        return platform_call(*platform,method,args_json,kwargs_json,output);
    } catch(const std::bad_alloc&) { return failure(output,"Platform request ran out of memory",QL2_ALLOCATION_ERROR); }
      catch(const std::invalid_argument& error) { return failure(output,error.what(),QL2_INVALID_ARGUMENT); }
      catch(const std::exception& error) { return failure(output,error.what(),QL2_TRANSPORT_ERROR); }
      catch(...) { return failure(output,"Unknown platform request failure",QL2_TRANSPORT_ERROR); }
}

void QL2_CALL ql2_platform_close(ql2_platform* platform) { delete platform; }
}
