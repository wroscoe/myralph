class GameUtils {
    static random(min, max) {
        return Math.random() * (max - min) + min;
    }

    static clearCanvas(ctx, canvas) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }

    static drawText(ctx, text, x, y, color = '#0f0', size = 20) {
        ctx.fillStyle = color;
        ctx.font = `${size}px 'Courier New'`;
        ctx.fillText(text, x, y);
    }
}