#include <Python.h>
#include <dlfcn.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifndef POSIX_SPAWN_SETEXEC
#define POSIX_SPAWN_SETEXEC 0x0040
#endif
extern char **environ;

static void disclaim(char *self, char **argv) {
    if (getenv("GEMCUE_DISCLAIMED")) {
        unsetenv("GEMCUE_DISCLAIMED");
        return;
    }
    int (*setdisclaim)(posix_spawnattr_t *, int) = dlsym(RTLD_DEFAULT, "responsibility_spawnattrs_setdisclaim");
    if (!setdisclaim) return;
    posix_spawnattr_t a;
    if (posix_spawnattr_init(&a)) return;
    posix_spawnattr_setflags(&a, POSIX_SPAWN_SETEXEC);
    setdisclaim(&a, 1);
    setenv("GEMCUE_DISCLAIMED", "1", 1);
    posix_spawn(NULL, self, NULL, &a, argv, environ);
    unsetenv("GEMCUE_DISCLAIMED");
    posix_spawnattr_destroy(&a);
}

int main(int argc, char **argv) {
    char exe[PATH_MAX], self[PATH_MAX], home[PATH_MAX];
    uint32_t n = sizeof exe;
    if (_NSGetExecutablePath(exe, &n) || !realpath(exe, self)) { fprintf(stderr, "gemcue: cannot locate itself\n"); return 3; }
    char dir[PATH_MAX], menu[PATH_MAX];
    strlcpy(dir, self, sizeof dir);
    int installed = argc == 2 && !strcmp(argv[1], "--installed");
    if ((argc == 1 || installed) && getppid() == 1) {
        snprintf(menu, sizeof menu, "%s/gemcue-menu", dirname(dir));
        posix_spawnattr_t a;
        pid_t pid;
        char *args[] = {menu, installed ? argv[1] : NULL, NULL};
        posix_spawnattr_init(&a);
        posix_spawnattr_setflags(&a, POSIX_SPAWN_SETSID);
        return posix_spawn(&pid, menu, NULL, &a, args, environ) ? 3 : 0;
    }
    disclaim(self, argv);

    snprintf(home, sizeof home, "%s/../Resources/python", dirname(dir));

    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    PyStatus ps = Py_PreInitialize(&pre);
    if (PyStatus_Exception(ps)) Py_ExitStatusException(ps);

    PyConfig c;
    PyConfig_InitIsolatedConfig(&c);
    PyStatus s = PyConfig_SetBytesString(&c, &c.home, home);
    if (!PyStatus_Exception(s)) s = PyConfig_SetBytesString(&c, &c.run_module, "gemcue");
    if (!PyStatus_Exception(s)) s = PyConfig_SetBytesString(&c, &c.executable, self);
    c.parse_argv = 0;
    c.write_bytecode = 0;
    if (!PyStatus_Exception(s)) s = PyConfig_SetBytesArgv(&c, argc, argv);
    if (!PyStatus_Exception(s)) s = Py_InitializeFromConfig(&c);
    PyConfig_Clear(&c);
    if (PyStatus_Exception(s)) Py_ExitStatusException(s);
    return Py_RunMain();
}
