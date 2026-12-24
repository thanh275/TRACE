// TRACE's disposable JavaScript lab. No web view, Objective-C bridge, network or file handles.
// Install the sandbox BEFORE parsing anything supplied by the model. Fail closed if unavailable.
#include <JavaScriptCore/JavaScript.h>
#include <sandbox.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <math.h>
#include <sys/resource.h>
#include <fcntl.h>
#include <errno.h>
#include <signal.h>
#include <sys/socket.h>
#include <netinet/in.h>

static void limit(int kind, rlim_t v) {
    struct rlimit current;
    if (getrlimit(kind, &current) != 0) _exit(70);
    if (v > current.rlim_max) v=current.rlim_max;
    struct rlimit r = {v, v};
    if (setrlimit(kind, &r) != 0) _exit(70);
}

static void isolate(void) {
    limit(RLIMIT_CPU, 2);
    limit(RLIMIT_FSIZE, 0);
    limit(RLIMIT_CORE, 0);
    limit(RLIMIT_NOFILE, 16);
    // The caller also enforces wall time and resident memory.
    alarm(4);
    char *error=NULL;
    const char *profile="(version 1)(deny default)(allow sysctl-read)";
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    if (sandbox_init(profile, 0, &error) != 0) _exit(71);
#pragma clang diagnostic pop
    // Reject the run unless both mandatory restrictions actually took effect.
    int file = open("/etc/hosts", O_RDONLY);
    if (file >= 0 || (errno != EPERM && errno != EACCES)) _exit(72);
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock >= 0) {
        // Darwin can allow creation of a socket but prohibit any bind or connect.
        struct sockaddr_in test={.sin_len=sizeof(test),.sin_family=AF_INET,.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
        if (bind(sock,(const struct sockaddr *)&test,sizeof(test))==0 || (errno != EPERM && errno != EACCES)) _exit(73);
        close(sock);
    } else if (errno != EPERM && errno != EACCES) _exit(73);
}

static char *read_block(size_t count) {
    char *b=calloc(count+1,1);
    if (!b || fread(b,1,count,stdin)!=count || memchr(b,0,count)) _exit(64);
    return b;
}

int main(void) {
    setenv("JSC_useJIT","false",1);
    JSGlobalContextRef ctx=JSGlobalContextCreate(NULL);
    if (!ctx) return 70;
    isolate();
    size_t nc,nd,count;
    char header[96];
    if (!fgets(header,sizeof(header),stdin) || sscanf(header,"%zu %zu %zu",&nc,&nd,&count)!=3 ||
        nc>16384 || nd>2000000 || count>8192 || !nc || !nd || !count) return 64;
    char *code=read_block(nc), *data=read_block(nd);
    JSStringRef text=JSStringCreateWithUTF8CString(data);
    JSValueRef values=JSValueMakeFromJSONString(ctx,text), error=NULL;
    if (!values || !JSValueIsArray(ctx,values)) return 65;
    JSStringRef param=JSStringCreateWithUTF8CString("bars");
    JSStringRef script=JSStringCreateWithUTF8CString(code);
    JSObjectRef fn=JSObjectMakeFunction(ctx,NULL,1,&param,script,NULL,1,&error);
    if (!fn || error) return 66;
    JSValueRef r=JSObjectCallAsFunction(ctx,fn,NULL,1,&values,&error);
    if (!r || error || !JSValueIsArray(ctx,r)) return 67;
    JSObjectRef obj=JSValueToObject(ctx,r,&error);
    JSStringRef len=JSStringCreateWithUTF8CString("length");
    if (error || !obj) return 67;
    JSValueRef size=JSObjectGetProperty(ctx,obj,len,&error);
    if (error || !size || !JSValueIsNumber(ctx,size) || JSValueToNumber(ctx,size,NULL)!=(double)count) return 67;
    for (size_t i=0;i<count;i++) {
        JSValueRef value=JSObjectGetPropertyAtIndex(ctx,obj,(unsigned)i,&error);
        if (!value || error || !JSValueIsNumber(ctx,value)) return 68;
        double d=JSValueToNumber(ctx,value,NULL);
        if (!isfinite(d) || fabs(d)>1e6) return 68;
        printf("%.13g\n",d);
    }
    fflush(stdout);
    // Drop the entire process. Do not retain globals or any code across experiments.
    _exit(0);
}
