import numpy as np

class NeuralNetwork:
    """
    A simple neural network implementation with one hidden layer.
    Uses sigmoid activation and backpropagation for training.
    """

    def __init__(self, input_size, hidden_size, output_size, learning_rate=0.1):
        """
        Initialize the neural network with random weights.

        Args:
            input_size (int): Number of input features
            hidden_size (int): Number of neurons in hidden layer
            output_size (int): Number of output neurons
            learning_rate (float): Learning rate for gradient descent
        """
        self.input_size = input_size
        self.hidden_size = hidden_size
        self.output_size = output_size
        self.learning_rate = learning_rate

        # Initialize weights with small random values
        # Weights from input to hidden layer
        self.W1 = np.random.uniform(-1, 1, (self.input_size, self.hidden_size))
        # Bias for hidden layer
        self.b1 = np.zeros((1, self.hidden_size))

        # Weights from hidden to output layer
        self.W2 = np.random.uniform(-1, 1, (self.hidden_size, self.output_size))
        # Bias for output layer
        self.b2 = np.zeros((1, self.output_size))

    def sigmoid(self, x):
        """
        Sigmoid activation function.

        Args:
            x (numpy.ndarray): Input array

        Returns:
            numpy.ndarray: Sigmoid of input
        """
        # Clip x to prevent overflow
        x = np.clip(x, -500, 500)
        return 1 / (1 + np.exp(-x))

    def sigmoid_derivative(self, x):
        """
        Derivative of sigmoid function.

        Args:
            x (numpy.ndarray): Input array (sigmoid output)

        Returns:
            numpy.ndarray: Derivative of sigmoid
        """
        return x * (1 - x)

    def forward(self, X):
        """
        Forward propagation through the network.

        Args:
            X (numpy.ndarray): Input data

        Returns:
            numpy.ndarray: Network output
        """
        # Hidden layer
        self.z1 = np.dot(X, self.W1) + self.b1
        self.a1 = self.sigmoid(self.z1)

        # Output layer
        self.z2 = np.dot(self.a1, self.W2) + self.b2
        self.a2 = self.sigmoid(self.z2)

        return self.a2

    def backward(self, X, y, output):
        """
        Backpropagation to calculate gradients and update weights.

        Args:
            X (numpy.ndarray): Input data
            y (numpy.ndarray): Target output
            output (numpy.ndarray): Predicted output
        """
        m = X.shape[0]  # Number of samples

        # Calculate error at output layer
        output_error = y - output
        output_delta = output_error * self.sigmoid_derivative(output)

        # Calculate error at hidden layer
        hidden_error = output_delta.dot(self.W2.T)
        hidden_delta = hidden_error * self.sigmoid_derivative(self.a1)

        # Update weights and biases
        self.W2 += self.a1.T.dot(output_delta) * self.learning_rate
        self.b2 += np.sum(output_delta, axis=0, keepdims=True) * self.learning_rate
        self.W1 += X.T.dot(hidden_delta) * self.learning_rate
        self.b1 += np.sum(hidden_delta, axis=0, keepdims=True) * self.learning_rate

    def train(self, X, y, epochs):
        """
        Train the neural network using backpropagation.

        Args:
            X (numpy.ndarray): Training input data
            y (numpy.ndarray): Training target data
            epochs (int): Number of training epochs
        """
        for epoch in range(epochs):
            # Forward propagation
            output = self.forward(X)

            # Backward propagation
            self.backward(X, y, output)

            # Print loss every 1000 epochs
            if epoch % 1000 == 0:
                loss = np.mean(np.square(y - output))
                print(f"Epoch {epoch}, Loss: {loss:.6f}")

    def predict(self, X):
        """
        Make predictions using the trained network.

        Args:
            X (numpy.ndarray): Input data

        Returns:
            numpy.ndarray: Predictions
        """
        return self.forward(X)