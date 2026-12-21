// Embed CPython in the signed DictaFern process so macOS can identify the requester.
#import <Foundation/Foundation.h>
#include <Python.h>

static void check(PyStatus status) {
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSBundle *bundle = NSBundle.mainBundle;
        NSString *root = bundle.resourcePath;
        PyConfig config;
        PyConfig_InitIsolatedConfig(&config);
        config.site_import = 0;
        config.write_bytecode = 0;
        config.module_search_paths_set = 1;
        check(PyConfig_SetBytesString(&config, &config.home, root.fileSystemRepresentation));
        check(PyConfig_SetBytesString(&config, &config.program_name, bundle.executablePath.fileSystemRepresentation));
        for (NSString *sub in @[@"app", @"stdlib", @"stdlib/lib-dynload", @"packages"]) {
            NSString *path = [root stringByAppendingPathComponent:sub];
            wchar_t *wide = Py_DecodeLocale(path.fileSystemRepresentation, NULL);
            if (!wide) return 1;
            check(PyWideStringList_Append(&config.module_search_paths, wide));
            PyMem_RawFree(wide);
        }
        check(PyConfig_SetBytesArgv(&config, argc, argv));
        check(Py_InitializeFromConfig(&config));
        PyConfig_Clear(&config);
        int result = PyRun_SimpleString("import launch; launch.run()");
        Py_FinalizeEx();
        return result != 0;
    }
}
