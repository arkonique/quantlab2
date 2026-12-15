#include <quantlab2/quantlab2.hpp>
#include <iostream>

int main(int argc, char** argv) {
    try {
        std::cout << quantlab2::Engine::call("pricing", R"({"spot":100,"strike":100,"rate":0.05,"volatility":0.2,"maturity":1})") << '\n';
        if(argc==3) {
            quantlab2::PlatformClient platform(argv[1],argv[2]);
            std::cout << platform.call("catalog") << '\n';
        }
        return 0;
    } catch(const quantlab2::Error& error) {
        std::cerr << error.what() << '\n';
        return int(error.status());
    }
}
