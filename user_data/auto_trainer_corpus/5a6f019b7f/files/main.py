# दो इनपुट (x1, x2) से सरल नियम सीखने का छोटा उदाहरण: आउटपुट = 2*x1 + 3*x2
data = [
    (1.0, 1.0, 5.0),
    (2.0, 1.0, 7.0),
    (1.0, 2.0, 8.0),
    (3.0, 2.0, 12.0),
]

w1 = 0.0
w2 = 0.0
bias = 0.0
learning_rate = 0.01

for epoch in range(2000):
    for x1, x2, target in data:
        prediction = w1 * x1 + w2 * x2 + bias
        error = prediction - target

        w1 -= learning_rate * error * x1
        w2 -= learning_rate * error * x2
        bias -= learning_rate * error

test_x1, test_x2 = 4.0, 3.0
test_pred = w1 * test_x1 + w2 * test_x2 + bias
print(f"अनुमानित मान (4, 3 के लिए): {test_pred:.2f} (असली मान: {2 * test_x1 + 3 * test_x2:.2f})")
