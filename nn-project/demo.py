import numpy as np
from neural_network import NeuralNetwork

def main():
    """
    Demo script that trains a neural network on the XOR problem.
    """
    print("Simple Neural Network - XOR Problem Demo")
    print("=" * 40)

    # XOR training data
    # Input: [x1, x2] -> Output: [x1 XOR x2]
    X = np.array([
        [0, 0],
        [0, 1],
        [1, 0],
        [1, 1]
    ], dtype=np.float32)

    y = np.array([
        [0],
        [1],
        [1],
        [0]
    ], dtype=np.float32)

    print("XOR Training Data:")
    for i in range(len(X)):
        print(f"  {X[i]} -> {y[i][0]}")
    print()

    # Create neural network
    # 2 inputs, 4 hidden neurons, 1 output
    network = NeuralNetwork(input_size=2, hidden_size=4, output_size=1, learning_rate=0.1)

    print("Training neural network...")
    print("Architecture: 2 -> 4 -> 1")
    print("Learning rate: 0.1")
    print()

    # Train the network
    network.train(X, y, epochs=10000)

    # Test the trained network
    print("\nTraining completed!")
    print("\nXOR Predictions:")
    print("-" * 30)

    predictions = network.predict(X)

    for i in range(len(X)):
        predicted = predictions[i][0]
        expected = y[i][0]
        print(f"[{X[i][0]}, {X[i][1]}] -> {predicted:.2f} (expected {expected})")

    # Calculate final accuracy
    print("\nFinal Results:")
    print("-" * 15)

    # Convert predictions to binary (0 or 1) using 0.5 threshold
    binary_predictions = (predictions > 0.5).astype(int)
    accuracy = np.mean(binary_predictions == y) * 100

    print(f"Accuracy: {accuracy:.1f}%")

    # Calculate final loss
    final_loss = np.mean(np.square(y - predictions))
    print(f"Final Loss: {final_loss:.6f}")

    # Show whether each prediction is correct
    print("\nCorrect Predictions:")
    for i in range(len(X)):
        correct = binary_predictions[i][0] == y[i][0]
        status = "✓" if correct else "✗"
        print(f"  {status} [{X[i][0]}, {X[i][1]}] -> {predictions[i][0]:.3f}")

if __name__ == "__main__":
    main()