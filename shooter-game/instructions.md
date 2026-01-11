# Create a Simple Shooter Game

Build a browser-based 2D space shooter game using HTML5 Canvas and vanilla JavaScript.

## Requirements

1. Create `index.html` with:
   - A canvas element (800x600)
   - Score display
   - Game over screen with restart button

2. Create `game.js` with:
   - Player ship at bottom of screen
   - Arrow keys or WASD to move left/right
   - Spacebar to shoot
   - Enemies spawning from top and moving down
   - Collision detection (bullets hit enemies, enemies hit player)
   - Score tracking (10 points per enemy)
   - 3 lives system
   - Increasing difficulty over time (faster/more enemies)

3. Create `styles.css` with:
   - Centered canvas
   - Dark background
   - Retro/arcade style fonts
   - Game over overlay styling

## Game Mechanics

- **Player**: Triangle or simple ship shape, moves horizontally only
- **Bullets**: Small rectangles, move upward
- **Enemies**: Simple shapes (squares/circles), move downward
- **Spawn Rate**: Start with 1 enemy every 2 seconds, increase over time
- **Speed**: Enemies start slow, get faster as score increases

## Controls
- ← → or A/D: Move ship
- Spacebar: Fire bullet
- Enter: Restart after game over

## To Test
Open `index.html` in a browser - should be immediately playable.
