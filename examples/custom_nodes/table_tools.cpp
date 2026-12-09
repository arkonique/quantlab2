#include <nlohmann/json.hpp>

// quantlab-node: {"function":"extract_column","name":"Extract retained column","abi":"json","parameters":[{"name":"data","type":"dataset"},{"name":"column","type":"string","default":"close"}],"outputs":[{"name":"rows","type":"array","items":{"type":"object"}},{"name":"count","type":"integer"}]}
nlohmann::json extract_column(const nlohmann::json& arguments) {
    auto rows = nlohmann::json::array();
    auto column = arguments.at("column").get<std::string>();
    for (const auto& row : arguments.at("data").at("records")) {
        rows.push_back({{"event_time", row.value("event_time", nlohmann::json())},
                        {"value", row.at(column)}, {"available_at", nullptr}});
    }
    return {{"rows", rows}, {"count", rows.size()}};
}
