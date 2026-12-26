import math

def train_and_predict():
    # Simple example: learn y = 2 * x + 1
    samples = [(1.0, 3.0), (2.0, 5.0), (3.0, 7.0), (4.0, 9.0)]
    weight = 0.0
    bias = 0.0
    learning_rate = 0.01

    for _ in range(2000):
        for x, target in samples:
            prediction = weight * x + bias
            error = prediction - target
            weight -= learning_rate * error * x
            bias -= learning_rate * error

    test_x = 5.0
    pred_5 = weight * test_x + bias
    print(f"x={test_x} के लिए अनुमानित मान: {pred_5:.2f} (सही मान 11.00)")

if __name__ == "__main__":
    train_and_predict()
