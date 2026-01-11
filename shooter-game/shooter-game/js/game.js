class SpaceShooterGame {
    constructor() {
        this.canvas = document.getElementById('gameCanvas');
        this.ctx = this.canvas.getContext('2d');
        this.player = new Player(this.canvas);
        this.enemyManager = new EnemyManager(this.canvas);
        this.projectiles = [];
        this.gameOver = false;

        this.setupEventListeners();
        this.enemyManager.startSpawning();
        this.gameLoop();
    }

    setupEventListeners() {
        document.addEventListener('keydown', (e) => {
            if (e.key === 'ArrowLeft' || e.key === 'a') this.player.moveLeft();
            if (e.key === 'ArrowRight' || e.key === 'd') this.player.moveRight();
            if (e.key === ' ') this.projectiles.push(this.player.shoot());
        });
    }

    gameLoop() {
        if (!this.gameOver) {
            GameUtils.clearCanvas(this.ctx, this.canvas);

            this.player.draw();
            this.enemyManager.updateEnemies();
            this.enemyManager.drawEnemies(this.ctx);

            this.projectiles.forEach((projectile, index) => {
                projectile.update();
                projectile.draw(this.ctx);
                if (projectile.isOffScreen(this.canvas)) {
                    this.projectiles.splice(index, 1);
                }
            });

            CollisionDetector.detectCollisions(this.player,
                this.enemyManager.enemies, this.projectiles);

            GameUtils.drawText(this.ctx, `Score: ${this.player.score}`, 10, 30);
            GameUtils.drawText(this.ctx, `Lives: ${this.player.lives}`, 10, 60);

            if (this.player.lives <= 0) {
                this.endGame();
            }

            requestAnimationFrame(() => this.gameLoop());
        }
    }

    endGame() {
        this.gameOver = true;
        this.enemyManager.stopSpawning();
        GameUtils.drawText(this.ctx, 'GAME OVER',
            this.canvas.width / 2 - 100, this.canvas.height / 2, '#f00', 40);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    new SpaceShooterGame();
});