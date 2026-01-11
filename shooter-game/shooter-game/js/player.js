class Player {
    constructor(canvas) {
        this.canvas = canvas;
        this.ctx = canvas.getContext('2d');
        this.width = 50;
        this.height = 50;
        this.x = canvas.width / 2 - this.width / 2;
        this.y = canvas.height - this.height - 10;
        this.speed = 5;
        this.lives = 3;
        this.score = 0;
        this.color = '#0f0';
    }

    draw() {
        this.ctx.fillStyle = this.color;
        this.ctx.beginPath();
        this.ctx.moveTo(this.x + this.width / 2, this.y);
        this.ctx.lineTo(this.x, this.y + this.height);
        this.ctx.lineTo(this.x + this.width, this.y + this.height);
        this.ctx.closePath();
        this.ctx.fill();
    }

    moveLeft() {
        this.x = Math.max(0, this.x - this.speed);
    }

    moveRight() {
        this.x = Math.min(this.canvas.width - this.width, this.x + this.speed);
    }

    takeDamage() {
        this.lives--;
    }

    shoot() {
        return new Projectile(this.x + this.width / 2, this.y, -10, 'player');
    }
}