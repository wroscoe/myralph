class Projectile {
    constructor(x, y, speed, type) {
        this.x = x;
        this.y = y;
        this.width = 5;
        this.height = 10;
        this.speed = speed;
        this.type = type;
        this.color = type === 'player' ? '#0f0' : '#f00';
    }

    update() {
        this.y += this.speed;
    }

    draw(ctx) {
        ctx.fillStyle = this.color;
        ctx.fillRect(this.x, this.y, this.width, this.height);
    }

    isOffScreen(canvas) {
        return this.y < 0 || this.y > canvas.height;
    }
}