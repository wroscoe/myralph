class Enemy {
    constructor(canvas) {
        this.canvas = canvas;
        this.width = 40;
        this.height = 40;
        this.x = Math.random() * (canvas.width - this.width);
        this.y = -this.height;
        this.speed = 2;
        this.color = '#f00';
    }

    update() {
        this.y += this.speed;
    }

    draw(ctx) {
        ctx.fillStyle = this.color;
        ctx.fillRect(this.x, this.y, this.width, this.height);
    }

    isOffScreen() {
        return this.y > this.canvas.height;
    }
}

class EnemyManager {
    constructor(canvas) {
        this.canvas = canvas;
        this.enemies = [];
        this.spawnInterval = null;
        this.spawnRate = 2000; // ms
        this.enemySpeed = 2;
    }

    spawn() {
        this.enemies.push(new Enemy(this.canvas));
    }

    startSpawning() {
        this.spawnInterval = setInterval(() => this.spawn(), this.spawnRate);
    }

    stopSpawning() {
        clearInterval(this.spawnInterval);
    }

    updateEnemies() {
        this.enemies.forEach(enemy => enemy.update());
        this.enemies = this.enemies.filter(enemy => !enemy.isOffScreen());
    }

    drawEnemies(ctx) {
        this.enemies.forEach(enemy => enemy.draw(ctx));
    }
}