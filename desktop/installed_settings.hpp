#pragma once
#include <filesystem>
#include <map>
#include <stdexcept>
#include <string>

// The installer writes two string fields. Reject malformed settings rather
// than opening a different, apparently empty user profile.
inline std::filesystem::path ParseInstalledHome(const std::wstring& text) {
    size_t at = !text.empty() && text.front() == 0xfeff ? 1 : 0;
    auto whitespace = [&] { while (at < text.size() && (text[at] == L' ' || text[at] == L'\t' || text[at] == L'\r' || text[at] == L'\n')) ++at; };
    auto expect = [&](wchar_t c) {
        whitespace();
        if (at == text.size() || text[at++] != c) throw std::runtime_error("Installed user-folder settings are invalid");
    };
    auto string = [&]() {
        expect(L'"');
        std::wstring value;
        while (at < text.size()) {
            wchar_t c = text[at++];
            if (c == L'"') return value;
            if (c < 32) throw std::runtime_error("Installed settings contain control characters");
            if (c == L'\\') {
                if (at == text.size()) throw std::runtime_error("Installed settings contain an unfinished escape");
                c = text[at++];
                if (c == L'u') {
                    unsigned code = 0;
                    for (int n = 0; n < 4; ++n) {
                        if (at == text.size()) throw std::runtime_error("Installed settings contain an unfinished Unicode escape");
                        const wchar_t h = text[at++];
                        unsigned digit;
                        if (h >= L'0' && h <= L'9') digit = h - L'0';
                        else if (h >= L'a' && h <= L'f') digit = h - L'a' + 10;
                        else if (h >= L'A' && h <= L'F') digit = h - L'A' + 10;
                        else throw std::runtime_error("Installed settings contain an invalid Unicode escape");
                        code = code * 16 + digit;
                    }
                    c = static_cast<wchar_t>(code);
                } else if (c == L'b') c = L'\b';
                else if (c == L'f') c = L'\f';
                else if (c == L'n') c = L'\n';
                else if (c == L'r') c = L'\r';
                else if (c == L't') c = L'\t';
                else if (c != L'"' && c != L'\\' && c != L'/') throw std::runtime_error("Installed settings contain an invalid escape");
            }
            value += c;
        }
        throw std::runtime_error("Installed settings contain an unfinished string");
    };
    expect(L'{');
    std::map<std::wstring, std::wstring> values;
    for (int i = 0; i < 2; ++i) {
        if (i) expect(L',');
        auto key = string(); expect(L':'); auto value = string();
        if (!values.emplace(key, value).second) throw std::runtime_error("Installed settings contain a duplicate field");
    }
    expect(L'}'); whitespace();
    if (at != text.size() || values[L"schema"] != L"quantlab2.installed.v1" || !values.count(L"state_directory"))
        throw std::runtime_error("Installed user-folder settings have an unsupported format");
    const auto& value = values.at(L"state_directory");
    for (size_t i = 0; i < value.size(); ++i) {
        if (value[i] < 32) throw std::runtime_error("Installed user-folder path contains control characters");
        if (value[i] >= 0xd800 && value[i] <= 0xdbff) {
            if (++i == value.size() || value[i] < 0xdc00 || value[i] > 0xdfff) throw std::runtime_error("Installed user-folder path contains invalid Unicode");
        } else if (value[i] >= 0xdc00 && value[i] <= 0xdfff) throw std::runtime_error("Installed user-folder path contains invalid Unicode");
    }
    const std::filesystem::path home(value);
    if (value.empty() || !home.is_absolute()) throw std::runtime_error("Installed user-folder path must be absolute");
    return home;
}
