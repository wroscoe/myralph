class CollisionDetector {
    static checkCollision(rect1, rect2) {
        return !(rect1.x > rect2.x + rect2.width ||
                 rect1.x + rect1.width < rect2.x ||
                 rect1.y > rect2.y + rect2.height ||
                 rect1.y + rect1.height < rect2.y);
    }

    static detectCollisions(player, enemies, projectiles) {
        // Enemy-Projectile Collision
        projectiles.forEach((projectile, projIndex) => {
            if (projectile.type === 'player') {
                enemies.forEach((enemy, enemyIndex) => {
                    if (this.checkCollision(projectile, enemy)) {
                        enemies.splice(enemyIndex, 1);
                        projectiles.splice(projIndex, 1);
                        player.score += 10;
                    }
                });
            }
        });

        // Enemy-Player Collision
        enemies.forEach(enemy => {
            if (this.checkCollision(player, enemy)) {
                player.takeDamage();
            }
        });
    }
}