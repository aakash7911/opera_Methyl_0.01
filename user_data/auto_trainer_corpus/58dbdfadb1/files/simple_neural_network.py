import numpy as np

def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))

def sigmoid_derivative(x):
    return x * (1.0 - x)

# Input: [hours_studied, practice_tests]
X = np.array([
    [1.0, 0.0],
    [2.0, 1.0],
    [4.0, 2.0],
    [5.0, 3.0],
])

# Output: 1 = pass, 0 = fail
y = np.array([[0.0], [0.0], [1.0], [1.0]])

rng = np.random.default_rng(42)
weights = rng.uniform(-1.0, 1.0, size=(2, 1))
bias = rng.uniform(-1.0, 1.0, size=(1,))
learning_rate = 0.5

for _ in range(5000):
    z = np.dot(X, weights) + bias
    prediction = sigmoid(z)
    error = y - prediction
    adjustment = error * sigmoid_derivative(prediction)
    weights += np.dot(X.T, adjustment) * learning_rate
    bias += np.sum(adjustment, axis=0) * learning_rate

test_input = np.array([3.5, 2.0])
test_pred = sigmoid(np.dot(test_input, weights) + bias)[0]
print(f"Pass probability for [3.5, 2.0]: {test_pred:.4f}")
