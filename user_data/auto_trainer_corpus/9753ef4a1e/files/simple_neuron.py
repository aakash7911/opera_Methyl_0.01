def train_neuron(inputs, targets, epochs=200, lr=0.1):
    weight = 0.0
    bias = 0.0

    for _ in range(epochs):
        for x, y in zip(inputs, targets):
            prediction = weight * x + bias
            error = prediction - y
            weight -= lr * error * x
            bias -= lr * error

    return weight, bias

# उदाहरण: y = 2 * x + 1 का पैटर्न सीखना
xs = [1.0, 2.0, 3.0, 4.0]
ys = [3.0, 5.0, 7.0, 9.0]

w, b = train_neuron(xs, ys)
print(f"सीखा गया भार: {w:.2f}, बायस: {b:.2f}")
print(f"x=5 के लिए अनुमान: {w * 5.0 + b:.2f}")
