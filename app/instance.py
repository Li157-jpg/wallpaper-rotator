"""Single desktop instance and cross-process window activation on Windows."""

import ctypes
from ctypes import wintypes

MUTEX_NAME = r"Local\WallpaperRotator.Application"
ACTIVATE_NAME = r"Local\WallpaperRotator.Activate"
WAIT_OBJECT = 0
WAIT_ABANDONED = 0x80
WAIT_TIMEOUT = 0x102

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel.CreateEventW.restype = wintypes.HANDLE
kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel.CreateMutexW.restype = wintypes.HANDLE
kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel.WaitForSingleObject.restype = wintypes.DWORD
for function in (kernel.SetEvent, kernel.ReleaseMutex, kernel.CloseHandle):
    function.argtypes = [wintypes.HANDLE]
    function.restype = wintypes.BOOL


class SingleInstance:
    def __enter__(self):
        self.primary = False
        self.mutex = None
        # Open the event first so early activation requests reach the initializing app.
        self.event = kernel.CreateEventW(None, False, False, ACTIVATE_NAME)
        if not self.event:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.mutex = kernel.CreateMutexW(None, False, MUTEX_NAME)
            if not self.mutex:
                raise ctypes.WinError(ctypes.get_last_error())
            result = kernel.WaitForSingleObject(self.mutex, 0)
            if result in (WAIT_OBJECT, WAIT_ABANDONED):
                self.primary = True
            elif result == WAIT_TIMEOUT:
                if not kernel.SetEvent(self.event):
                    raise ctypes.WinError(ctypes.get_last_error())
            else:
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        if self.mutex:
            if self.primary:
                kernel.ReleaseMutex(self.mutex)
            kernel.CloseHandle(self.mutex)
        kernel.CloseHandle(self.event)

    def activation_requested(self):
        return kernel.WaitForSingleObject(self.event, 0) == WAIT_OBJECT
