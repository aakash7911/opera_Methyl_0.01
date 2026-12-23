FILE: simple_neural_net.py
import math

# एक सरल न्यूरॉन जो XOR पैटर्न सीखने की कोशिश करता है
# इनपुट: (x1, x2) -> आउटपुट: x1 XOR x2
training_data = [
    ([0.0, 0.0], 0.0),
    ([0.0, 1.0], 1.0),
    ([1.0, 0.0], 1.0),
    ([1.0, 1.0], 0.0),
]

def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))

def sigmoid_derivative(y):
    return y * (1.0 - y)

# 2 इनपुट -> 2 हिडन न्यूरॉन -> 1 आउटपुट न्यूरॉन
w_hidden = [[0.5, -0.5], [-0.5, 0.5]]
b_hidden = [0.0, 0.0]
w_out = [0.5, 0.5]
b_out = 0.0
lr = 0.5

for _ in range(5000):
    for (x1, x2), target in training_data:
        h1 = sigmoid(x1 * w_hidden[0][0] + x2 * w_hidden[0][1] + b_hidden[0])
        h2 = sigmoid(x1 * w_hidden[1][0] + x2 * w_hidden[1][1] + b_hidden[1])
        pred = sigmoid(h1 * w_out[0] + h2 * w_out[1] + b_out)

        error = target - pred
        d_out = error * sigmoid_derivative(pred)

        d_h1 = d_out * w_out[0] * sigmoid_derivative(h1)
        d_h2 = d_out * w_out[1] * sigmoid_derivative(h2)

        w_out[0] += lr * d_out * h1
        w_out[1] += lr * d_out * h2
        b_out += lr * d_out

        w_hidden[0][0] += lr * d_h1 * x1
        w_hidden[0][1] += lr * d_h1 * x2
        b_hidden[0] += lr * d_h1

        w_hidden[1][0] += lr * d_h2 * x1
        w_hidden[1][1] += lr * d_h2 * x2
        b_hidden[1] += lr * d_h2

for x1, x2 in [
    [0.0, 0.0],
    [0.0, 1.0],
    [1.0, 0.0],
    [1.0, 1.0],
]:
    h1 = sigmoid(x1 * w_hidden[0][0] + x2 * w_hidden[0][1] + b_hidden[0])
    h2 = sigmoid(x1 * w_hidden[1][0] + x2 * w_hidden[1][1] + b_hidden[1])
    pred = sigmoid(h1 * w_out[0] + h2 * w_out[1] + b_out)
    print(f"इनपुट ({int(x1)}, {int(x2)}) -> अनुमान: {pred:.3f}")
