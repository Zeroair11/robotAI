#pragma once

#include <functional>
#include "esp_err.h"

namespace edubot::hal {

enum class InputEvent {
    kPttPress,
    kPttRelease,
    kPttLongHold5s,
    kVolUp,
    kVolDown,
    kTouchHeadPat,
};

class HalButtons {
public:
    using Callback = std::function<void(InputEvent)>;

    esp_err_t Init(Callback callback);
    bool IsPttHeldAtBoot() const;

private:
    static void PollTask(void* arg);
    Callback callback_;
};

}  // namespace edubot::hal
