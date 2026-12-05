#include "core.h"

#include <vector>

int core_size() {
    return static_cast<int>(std::vector<int>{1, 2, 3}.size());
}
