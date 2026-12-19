#define NOMINMAX
#include <windows.h>
#include <comdef.h>
#include <filesystem>
#include <string>

#pragma warning(push)
#pragma warning(disable: 4192 4278)
#import "ksConstants3D.tlb" no_namespace named_guids
#import "ksConstants.tlb" no_namespace named_guids
#import "kAPI7.tlb" no_namespace named_guids
#pragma warning(pop)

extern "C" IMAGE_DOS_HEADER __ImageBase;

namespace {
namespace fs = std::filesystem;

fs::path ModuleDirectory(HMODULE module)
{
    std::wstring path(32768, L'\0');
    const DWORD length = GetModuleFileNameW(module, path.data(), DWORD(path.size()));
    if (!length || length == path.size())
        throw L"Не удалось определить путь модуля.";
    path.resize(length);
    return fs::path(path).parent_path();
}

#ifndef RAZVERTKA_STANDALONE
fs::path Setting(const fs::path& ini, const wchar_t* key)
{
    std::wstring value(32768, L'\0');
    const DWORD length = GetPrivateProfileStringW(L"worker", key, L"", value.data(),
                                                  DWORD(value.size()), ini.c_str());
    value.resize(length);
    if (!fs::path(value).is_absolute() || value.find(L'"') != std::wstring::npos)
        throw L"HELPER_MISSING. Проверьте пути в Razvertka.ini.";
    return value;
}
#endif

struct ApiModule
{
    HMODULE handle = LoadLibraryW((ModuleDirectory(nullptr) / L"kAPI7.dll").c_str());
    ~ApiModule() { if (handle) FreeLibrary(handle); }

    IApplicationPtr Application() const
    {
        using Factory = LPDISPATCH(WINAPI*)();
        const auto create = handle ? reinterpret_cast<Factory>(
            GetProcAddress(handle, "CreateKompasApplication")) : nullptr;
        if (!create)
            throw L"В процессе КОМПАСа недоступен API7.";
        return IApplicationPtr(IDispatchPtr(create(), false));
    }
};

long ActiveFrame(const IKompasDocumentPtr& doc)
{
    if (!doc)
        return 0;
    IDocumentFramesPtr frames = doc->GetDocumentFrames();
    long result = 0;
    for (long i = 0; i < frames->GetCount(); ++i)
    {
        IDocumentFramePtr frame = frames->GetItem(_variant_t(i));
        if (frame->GetActive())
        {
            if (result)
                throw L"Не удалось однозначно определить активное окно детали.";
            result = frame->GetHWND();
        }
    }
    if (!result)
        throw L"Не найдено активное окно документа.";
    return result;
}
} // namespace

void LaunchDiagnostic(bool edit)
{
    const auto directory = ModuleDirectory(reinterpret_cast<HMODULE>(&__ImageBase));
#ifdef RAZVERTKA_STANDALONE
    const auto root = directory;
    const auto executable = directory / L"RazvertkaWorker.exe";
    if (!fs::is_regular_file(executable))
        throw L"HELPER_MISSING. Рядом с библиотекой нет RazvertkaWorker.exe. Восстановите комплект.";
    std::wstring command = L"\"" + executable.wstring() + L"\" ";
#else
    const auto ini = directory / L"Razvertka.ini";
    const auto executable = Setting(ini, L"Python");
    const auto root = Setting(ini, L"Root");
    if (!fs::is_regular_file(executable) || !fs::is_regular_file(root / L"probes/v24/worker.py"))
        throw L"HELPER_MISSING. Не найден Python или probes/v24/worker.py.";
    std::wstring command = L"\"" + executable.wstring() + L"\" -B -m probes.v24.worker ";
#endif

    ApiModule api;
    auto app = api.Application();
    if (!app)
        throw L"Недоступен экземпляр КОМПАСа.";
    IKompasDocumentPtr doc = app->GetActiveDocument();
    GUID guid{};
    wchar_t nonce[40]{};
    if (FAILED(CoCreateGuid(&guid)) || !StringFromGUID2(guid, nonce, 40))
        throw L"Не удалось создать идентификатор команды.";

    // Pass only scalar values. No COM pointer crosses the process boundary.
    command += edit ? L"edit " : L"create ";
    command += std::to_wstring(GetCurrentProcessId()) + L" " +
               std::to_wstring(app->GetMainWindowHandle()) + L" " +
               std::to_wstring(ActiveFrame(doc)) + L" " + nonce + L" " +
               std::to_wstring(doc ? doc->GetReference() : 0);
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process{};
    if (!CreateProcessW(executable.c_str(), command.data(), nullptr, nullptr, FALSE,
                        CREATE_NO_WINDOW, nullptr, root.c_str(), &startup, &process))
        throw L"HELPER_START_FAILED. Не удалось запустить помощник.";
    // Waiting here would block API7 calls back to KOMPAS.
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
}
