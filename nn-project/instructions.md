# Create a Simple Neural Network

Build a simple neural network from scratch in Python (no PyTorch/TensorFlow, just NumPy).

## Requirements

1. Create a `neural_network.py` with:
   - A `NeuralNetwork` class that supports:
     - Configurable layers (input, hidden, output sizes)
     - Forward propagation
     - Backpropagation with gradient descent
     - Sigmoid activation function
   - Training method that takes X, y data
   - Predict method for inference

2. Create a `demo.py` that:
   - Trains the network on the XOR problem (classic NN test)
   - Prints training loss every 1000 epochs
   - Shows final predictions for all XOR inputs
   - Demonstrates the network learned correctly

3. Create a `requirements.txt` with just numpy

4. Make sure it runs with: `python demo.py`

## Expected Output
```
Training...
Epoch 1000, Loss: 0.2xxx
Epoch 2000, Loss: 0.1xxx
...
Epoch 10000, Loss: 0.00xx

XOR Predictions:
[0, 0] -> 0.02 (expected 0)
[0, 1] -> 0.98 (expected 1)
[1, 0] -> 0.97 (expected 1)
[1, 1] -> 0.03 (expected 0)
```

Keep it simple and well-commented for learning purposes.
