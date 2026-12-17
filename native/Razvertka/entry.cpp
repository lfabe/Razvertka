#include <windows.h>
#include "resource.h"

void LaunchDiagnostic(bool edit);

extern "C" int WINAPI LIBRARYID() noexcept
{
    return IDR_LIB;
}

extern "C" void WINAPI LIBRARYENTRY(unsigned int command) noexcept
{
    if (command != ID_CREATE && command != ID_EDIT)
        return;

    try
    {
        LaunchDiagnostic(command == ID_EDIT);
    }
    catch (const wchar_t* reason)
    {
        MessageBoxW(GetActiveWindow(), reason, L"Развёртки с нахлёстом", MB_ICONWARNING);
    }
    catch (...)
    {
        MessageBoxW(GetActiveWindow(), L"Не удалось получить контекст КОМПАСа.",
                    L"Развёртки с нахлёстом", MB_ICONWARNING);
    }
}
