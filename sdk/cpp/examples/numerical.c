#include <quantlab2/quantlab2.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    const char* request="{\"method\":\"version\",\"params\":{}}";
    ql2_buffer output={NULL,0};
    ql2_status status=ql2_evaluate_json(request,strlen(request),&output);
    if(output.data) puts(output.data);
    ql2_buffer_free(&output);
    return (int)status;
}
