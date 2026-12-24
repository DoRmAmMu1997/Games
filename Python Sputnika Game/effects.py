"""Transient visual effects such as particles, popups, and screen shake."""

# Beginner note:
# This file handles the "juicy" feedback that makes the game feel responsive.
# None of these effects change the score or physics rules directly.
# They only make events easier and more satisfying to notice.

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from settings import (
    POPUP_FADE_SHARE,
    POPUP_LINE_HEIGHT,
    POPUP_OUTLINE,
    POPUP_STACK_WIDTH,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SOFT_WHITE,
    WHITE,
)


@dataclass(slots=True)
class Particle:
    """A tiny moving dot used for impact and merge bursts."""

    # Each particle keeps only the minimum data needed to animate itself.
    position: pygame.Vector2
    velocity: pygame.Vector2
    color: tuple[int, int, int]
    radius: float
    life: float
    gravity: float = 0.0

    def update(self, dt: float) -> None:
        """Move the particle forward and age it out."""
        self.life -= dt
        self.velocity.y += self.gravity * dt
        # A small per-frame slowdown (air drag) so sprays ease out instead of
        # flying at constant speed.
        self.velocity *= 0.985
        self.position += self.velocity * dt


@dataclass(slots=True)
class RingPulse:
    """An expanding outline ring used mainly for merges."""

    # A ring pulse starts small, grows outward, and fades as `life` approaches zero.
    position: pygame.Vector2
    color: tuple[int, int, int]
    radius: float
    growth: float
    life: float

    def update(self, dt: float) -> None:
        """Increase the ring radius while reducing its remaining lifetime."""
        self.life -= dt
        self.radius += self.growth * dt


@dataclass(slots=True)
class PopupText:
    """Floating score text such as `+24` or milestone announcements."""

    # `scale` lets special messages look larger without needing a second font.
    text: str
    position: pygame.Vector2
    velocity: pygame.Vector2
    color: tuple[int, int, int]
    life: float
    scale: float = 1.0
    # How long the popup lives in total. Filled in from `life` when the popup
    # is created, so the fade can be measured against the popup's own lifetime.
    duration: float = 0.0

    def __post_init__(self) -> None:
        """Remember the popup's full lifetime for the fade-out."""
        if self.duration <= 0.0:
            self.duration = self.life

    def update(self, dt: float) -> None:
        """Move upward gently while fading over time."""
        self.life -= dt
        self.position += self.velocity * dt
        self.velocity *= 0.92


def popup_alpha(popup: PopupText) -> int:
    """Return a popup's opacity: fully opaque at first, then fading to zero.

    The popup stays at full strength until only `POPUP_FADE_SHARE` of its own
    lifetime is left, then fades out smoothly. (Measuring every popup against
    one shared lifetime made short score popups start already half faded.)
    """
    fade_window = popup.duration * POPUP_FADE_SHARE
    if fade_window <= 0.0:
        return 0
    return int(255 * max(0.0, min(1.0, popup.life / fade_window)))


class EffectsManager:
    """Central place for creating, updating, and drawing temporary effects.

    The game calls the spawn helpers (`impact`, `merge`, `announce`, `combo`,
    `reward_burst`) when something happens, then `update(dt)` and `draw()`
    once per frame. Effects are fire-and-forget: each one counts its own
    `life` down and is dropped once it reaches zero.

    Attributes:
        particles: Live spark dots from impacts and merges.
        rings: Live expanding outline rings.
        popups: Live floating texts (score gains, combos, announcements).
        overlay: One reusable full-screen transparent surface that rings and
            particles are drawn onto before it is blitted in a single step.
        trauma: Screen-shake strength from 0 to 1. Spawners add to it,
            `update()` lets it decay, and `camera_offset()` turns it into a
            random jitter that the game adds to every world position.

    Beginner note:
    - Effects use the module-level `random` rather than the game's seeded
      generator, because they are purely cosmetic and never change gameplay.
    """

    def __init__(self) -> None:
        """Start with no effects, no shake, and one cleared overlay surface."""
        # Separate lists keep each effect type easy to manage and debug.
        self.particles: list[Particle] = []
        self.rings: list[RingPulse] = []
        self.popups: list[PopupText] = []

        # Reusing one transparent overlay surface is cheaper than creating a new
        # full-screen surface every frame.
        self.overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)

        # `trauma` is a common game-dev term for shake intensity.
        # Higher trauma means stronger camera shake.
        self.trauma = 0.0

    def _add_popup(self, popup: PopupText) -> None:
        """Add a popup, nudging it upward until it no longer overlaps another.

        Cascades spawn several score and combo popups at almost the same spot
        in one frame; without this they pile up into an unreadable smear.
        Each popup is treated as a box `POPUP_LINE_HEIGHT * scale` tall; two
        popups closer than `POPUP_STACK_WIDTH` sideways count as one column.

        Beginner note:
        - The new popup only ever moves *up*, so once it is above a popup it
          can never collide with that one again. That guarantees the loop ends.
        """
        moved = True
        while moved:
            moved = False
            for other in self.popups:
                gap = (POPUP_LINE_HEIGHT * popup.scale + POPUP_LINE_HEIGHT * other.scale) / 2
                same_column = abs(other.position.x - popup.position.x) < POPUP_STACK_WIDTH
                if same_column and abs(other.position.y - popup.position.y) < gap:
                    # One extra pixel keeps a real gap and guarantees progress
                    # even when floating-point rounding lands exactly on the edge.
                    popup.position.y = other.position.y - gap - 1.0
                    moved = True
        self.popups.append(popup)

    def add_shake(self, amount: float) -> None:
        """Increase the camera-shake amount, clamped to a safe maximum."""
        self.trauma = min(1.0, self.trauma + amount)

    def impact(self, position: pygame.Vector2, color: tuple[int, int, int], strength: float) -> None:
        """Create a small impact burst when a collision is strong enough.

        Args:
            position: The contact point, where the sparks start.
            color: Colour of the body that was hit.
            strength: Impact speed in pixels per second. Below 180 nothing is
                drawn here (the body still squashes and a soft thud still
                plays); above it, a harder hit gives more and faster sparks.
        """
        if strength < 180.0:
            # Quiet collisions are ignored so the screen is not noisy all the time.
            return
        count = 5 + int(strength / 120.0)
        for _ in range(count):
            # Pick a random mostly-upward direction so impact debris sprays nicely.
            direction = pygame.Vector2(random.uniform(-1.0, 1.0), random.uniform(-1.0, 0.2))
            if direction.length_squared() == 0.0:
                direction = pygame.Vector2(1.0, 0.0)
            direction = direction.normalize()
            speed = random.uniform(80.0, 220.0) + strength * 0.15
            self.particles.append(
                Particle(
                    position=pygame.Vector2(position),
                    velocity=direction * speed,
                    color=color,
                    radius=random.uniform(2.0, 5.0),
                    life=random.uniform(0.18, 0.34),
                    gravity=180.0,
                )
            )
        self.add_shake(min(0.12, strength / 2600.0))

    def merge(self, position: pygame.Vector2, color: tuple[int, int, int], score_gain: int, target_tier: int) -> None:
        """Create the bigger celebration effect used for successful merges.

        One merge spawns three things at `position`: a ring of particles flying
        out in every direction, one expanding `RingPulse`, and a floating
        `+score_gain` popup. All of them, plus the screen shake, grow with
        `target_tier` so bigger merges feel weightier.

        Args:
            position: Where the merged body appears.
            color: Tier colour used for particles and the ring.
            score_gain: Points to show in the popup.
            target_tier: Tier index of the newly created body.
        """
        # Bigger tiers produce bigger bursts.
        burst_count = 16 + target_tier * 2
        for _ in range(burst_count):
            # A random direction all the way round the circle: `tau` is a full
            # turn in radians, and (cos, sin) of an angle is the arrow of
            # length 1 that points that way.
            angle = random.uniform(0.0, math.tau)
            speed = random.uniform(90.0, 260.0) + target_tier * 12.0
            velocity = pygame.Vector2(math.cos(angle), math.sin(angle)) * speed
            self.particles.append(
                Particle(
                    position=pygame.Vector2(position),
                    velocity=velocity,
                    color=color,
                    radius=random.uniform(2.0, 6.0),
                    life=random.uniform(0.24, 0.42),
                    gravity=40.0,
                )
            )

        # The expanding ring helps merges read instantly even in a busy stack.
        self.rings.append(
            RingPulse(
                position=pygame.Vector2(position),
                color=color,
                radius=18.0,
                growth=180.0 + target_tier * 12.0,
                life=0.34,
            )
        )

        # Floating score text rewards the player immediately.
        self._add_popup(
            PopupText(
                text=f"+{score_gain}",
                position=pygame.Vector2(position.x, position.y - 10.0),
                velocity=pygame.Vector2(0.0, -88.0),
                color=WHITE,
                life=0.9,
                scale=1.0 + min(0.4, target_tier * 0.03),
            )
        )
        self.add_shake(0.12 + target_tier * 0.018)

    def announce(self, text: str, position: pygame.Vector2) -> None:
        """Spawn a larger text popup for milestones such as reaching the top tier."""
        self._add_popup(
            PopupText(
                text=text,
                position=pygame.Vector2(position),
                velocity=pygame.Vector2(0.0, -50.0),
                color=SOFT_WHITE,
                life=1.4,
                scale=1.5,
            )
        )
        self.add_shake(0.28)

    def combo(self, count: int, position: pygame.Vector2) -> None:
        """Spawn a small popup celebrating a chain of quick back-to-back merges."""
        self._add_popup(
            PopupText(
                text=f"Combo x{count}",
                position=pygame.Vector2(position.x, position.y - 34.0),
                velocity=pygame.Vector2(0.0, -70.0),
                color=(255, 214, 90),
                life=1.0,
                scale=1.2,
            )
        )

    def reward_burst(self, position: pygame.Vector2, color: tuple[int, int, int]) -> None:
        """Create an extra-celebratory burst for a milestone.

        The game uses it for reaching the top tier and for a new lifetime-best
        tier. This is deliberately bigger than a normal merge burst: more
        particles, two expanding rings, and a strong screen shake.
        """
        for _ in range(40):
            angle = random.uniform(0.0, math.tau)
            speed = random.uniform(160.0, 430.0)
            velocity = pygame.Vector2(math.cos(angle), math.sin(angle)) * speed
            self.particles.append(
                Particle(
                    position=pygame.Vector2(position),
                    velocity=velocity,
                    color=color,
                    radius=random.uniform(3.0, 7.0),
                    life=random.uniform(0.4, 0.78),
                    gravity=30.0,
                )
            )
        # Two rings of different starting size add depth to the celebration.
        for start_radius in (16.0, 30.0):
            self.rings.append(
                RingPulse(
                    position=pygame.Vector2(position),
                    color=color,
                    radius=start_radius,
                    growth=270.0,
                    life=0.5,
                )
            )
        self.add_shake(0.4)

    def update(self, dt: float) -> None:
        """Advance and prune every active effect object."""
        self.trauma = max(0.0, self.trauma - dt * 1.3)

        # Rebuild each list with only still-alive effects, then update survivors.
        # This is a simple pattern beginners will see often in games:
        # "throw away expired objects, then advance the active ones."
        self.particles = [particle for particle in self.particles if particle.life > 0.0]
        for particle in self.particles:
            particle.update(dt)

        self.rings = [ring for ring in self.rings if ring.life > 0.0]
        for ring in self.rings:
            ring.update(dt)

        self.popups = [popup for popup in self.popups if popup.life > 0.0]
        for popup in self.popups:
            popup.update(dt)

    def camera_offset(self) -> pygame.Vector2:
        """Convert current shake intensity into a random camera offset."""
        if self.trauma <= 0.0:
            return pygame.Vector2()

        # The camera offset is re-randomised every frame, which reads as a
        # jitter. Squaring trauma makes small values subtle while big values still feel punchy.
        amount = self.trauma * self.trauma * 16.0
        return pygame.Vector2(random.uniform(-amount, amount), random.uniform(-amount, amount))

    def draw(self, target: pygame.Surface, assets, camera_offset: pygame.Vector2) -> None:
        """Render all effects on top of the playfield.

        Rings and particles are drawn first onto the shared transparent
        `overlay`, which is then blitted once. Popups are drawn afterwards,
        each on its own small surface with a dark outline, so they appear above
        every spark. Every position is shifted by `camera_offset` so effects
        shake together with the bodies.

        Args:
            target: Surface to draw on.
            assets: The `AssetLibrary`, used for its `body_font`.
            camera_offset: Current screen-shake offset.

        Beginner note:
        - Colours with four numbers `(r, g, b, alpha)` only blend when drawn on
          a surface that has per-pixel alpha (`pygame.SRCALPHA`). That is why
          rings and particles go onto the overlay instead of straight onto the
          opaque screen.
        - `Surface.set_alpha()` fades a whole surface at once, which is how
          each popup fades out as one piece.
        """
        # Clear the reusable transparent overlay surface first.
        self.overlay.fill((0, 0, 0, 0))

        for ring in self.rings:
            # As `life` shrinks, alpha also shrinks so the ring fades out.
            # 0.34 s is an ordinary merge ring's whole life. A reward ring
            # lives longer, so it stays at full strength until then.
            alpha = int(max(0.0, min(1.0, ring.life / 0.34)) * 170)
            pygame.draw.circle(
                self.overlay,
                (*ring.color, alpha),
                (int(ring.position.x + camera_offset.x), int(ring.position.y + camera_offset.y)),
                int(ring.radius),
                4,
            )

        for particle in self.particles:
            # Particles fade with their remaining life as well.
            # 0.42 s is the longest an ordinary merge spark lives.
            alpha = int(max(0.0, min(1.0, particle.life / 0.42)) * 255)
            pygame.draw.circle(
                self.overlay,
                (*particle.color, alpha),
                (int(particle.position.x + camera_offset.x), int(particle.position.y + camera_offset.y)),
                max(1, int(particle.radius)),
            )

        target.blit(self.overlay, (0, 0))

        for popup in self.popups:
            # Text popups are rendered after the overlay so they sit on top of
            # every spark, and each one is its own surface so it can be scaled
            # and faded as a whole without affecting anything else.
            # Each popup is built on its own alpha surface: a dark outline (the
            # text stamped at small offsets all around) with the coloured text
            # on top, so it stays readable over bright, busy orbs.
            text = assets.body_font.render(popup.text, True, popup.color)
            outline = assets.body_font.render(popup.text, True, POPUP_OUTLINE)
            thickness = 2
            base = pygame.Surface(
                (text.get_width() + thickness * 2, text.get_height() + thickness * 2), pygame.SRCALPHA
            )
            for dx in (-thickness, 0, thickness):
                for dy in (-thickness, 0, thickness):
                    if dx or dy:
                        base.blit(outline, (thickness + dx, thickness + dy))
            base.blit(text, (thickness, thickness))
            if abs(popup.scale - 1.0) > 0.01:
                width = max(1, int(base.get_width() * popup.scale))
                height = max(1, int(base.get_height() * popup.scale))
                base = pygame.transform.smoothscale(base, (width, height))
            base.set_alpha(popup_alpha(popup))
            center = (int(popup.position.x + camera_offset.x), int(popup.position.y + camera_offset.y))
            target.blit(base, base.get_rect(center=center))
