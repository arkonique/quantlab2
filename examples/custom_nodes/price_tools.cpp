#include <stdexcept>
#include <vector>

double simple_return(double current, double previous) {
    if (previous <= 0) throw std::invalid_argument("Previous price must be positive");
    return current / previous - 1;
}

double vector_mean(const std::vector<double>& values) {
    if (values.empty()) throw std::invalid_argument("Select at least one value");
    double total = 0;
    for (double value : values) total += value;
    return total / values.size();
}
