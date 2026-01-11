import { useState } from 'react';
import './Counter.css';

const Counter = () => {
  const [count, setCount] = useState(0);

  const increment = () => {
    setCount(count + 1);
  };

  const decrement = () => {
    setCount(count - 1);
  };

  const reset = () => {
    setCount(0);
  };

  return (
    <div className="counter-container">
      <div className="counter-display">
        <span className="count-number">{count}</span>
      </div>
      <div className="button-container">
        <button className="counter-button increment" onClick={increment}>
          Increment
        </button>
        <button className="counter-button decrement" onClick={decrement}>
          Decrement
        </button>
        <button className="counter-button reset" onClick={reset}>
          Reset
        </button>
      </div>
    </div>
  );
};

export default Counter;