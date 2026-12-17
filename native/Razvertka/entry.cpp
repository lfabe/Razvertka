#include <windows.h>
#include "resource.h"

extern "C" int WINAPI LIBRARYID() noexcept
{
    return IDR_LIB;
}

extern "C" void WINAPI LIBRARYENTRY(unsigned int command) noexcept
{
    // The diagnostic build deliberately has no document or COM dependencies.
    const wchar_t* message;
    switch (command)
    {
    case ID_CREATE:
        message = L"Команда «Создать» доступна. Новая деталь не создавалась.";
        break;
    case ID_EDIT:
        message = L"Команда «Изменить» доступна. Деталь не изменена.";
        break;
    default:
        return;
    }

    MessageBoxW(GetActiveWindow(), message, L"Развёртки с нахлёстом — диагностика",
                MB_OK | MB_ICONINFORMATION);
}
