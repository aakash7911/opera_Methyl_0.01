import math

def train_and_predict():
    # सरल उदाहरण: x से y = 2 * x का संबंध सीखना
    training_data = [(1.0, 2.0), (2.0, 4.0), (3.0, 6.0), (4.0, 8.0)]
    weight = 0.1
    learning_rate = 0.01

    for _ in range(500):
        for x, target in training_data:
            prediction = weight * x
            error = prediction - target
            gradient = error * x
            weight -= learning_rate * gradient

    test_x = 5.0
    print("Predicted y for x=5:", round(weight * test_x, 2))
    print("Learned weight:", round(weight, 4))

if __name__ == "__main__":
    train_and_predict()
