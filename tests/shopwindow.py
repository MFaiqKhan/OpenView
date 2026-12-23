"""A window whose cards slide by, each with a "Buy" button that looks like all the others (for tests/windows_desktop.py).

    python shopwindow.py LOG SPEED      LOG gets the time it started, and the name of every card whose button was hit"""
import sys
import time
import tkinter as tk

W, H, CARD, GAP, TOP = 1000, 500, 210, 30, 60
NAMES = ["Apples", "Bananas", "Cherries", "Dates", "Eggs", "Figs", "Grapes", "Honey", "Ice", "Jam"]
BLUE, DARK = "#1f6feb", "#0b3d91"


def place(i: int, t: float, speed: float) -> float:
    """Where the left edge of card number i is, t seconds after the start."""
    return (i % 5 * (CARD + GAP) + speed * t) % (5 * (CARD + GAP)) - CARD


def button(i: int, t: float, speed: float) -> tuple[float, float, float, float]:
    x, y = place(i, t, speed), TOP + i // 5 * 215
    return x + 16, y + 120, x + 126, y + 156


def main():
    log, speed = sys.argv[1], float(sys.argv[2])
    root = tk.Tk()
    root.title("Shop window")
    root.geometry(f"{W}x{H}+60+60")
    c = tk.Canvas(root, width=W, height=H, bg="white", highlightthickness=0)
    c.pack()
    still = c.create_rectangle(20, 10, 180, 46, outline="", fill=BLUE)
    c.create_text(100, 28, text="Your basket", fill="white", font=("Arial", 12))
    at, faces = [], []
    for i, name in enumerate(NAMES):
        x, y, tag = i % 5 * (CARD + GAP), TOP + i // 5 * 215, f"card{i}"
        c.create_rectangle(x, y, x + CARD, y + 180, outline="#bbbbbb", fill="#fafafa", tags=tag)
        c.create_text(x + 16, y + 26, text=name, anchor="w", font=("Arial", 14), tags=tag)
        c.create_text(x + 16, y + 62, text=f"{3 * i + 4}.50 a box", anchor="w", font=("Arial", 11), tags=tag)
        faces.append(c.create_rectangle(x + 16, y + 120, x + 126, y + 156, outline="", fill=BLUE, tags=tag))
        c.create_text(x + 71, y + 138, text="Buy", fill="white", font=("Arial", 12), tags=tag)
        at.append(x)
    t0 = time.time()

    def on(x, y):
        t = time.time() - t0
        return next((i for i in range(len(NAMES)) if (b := button(i, t, speed))[0] <= x <= b[2] and b[1] <= y <= b[3]), None)

    def step():
        t = time.time() - t0
        for i in range(len(NAMES)):
            x = round(place(i, t, speed))
            c.move(f"card{i}", x - at[i], 0)
            at[i] = x
        root.after(8, step)

    def over(e):
        k = on(e.x, e.y)
        for i, f in enumerate(faces):
            c.itemconfig(f, fill=DARK if i == k else BLUE)
        c.itemconfig(still, fill=DARK if 20 <= e.x <= 180 and 10 <= e.y <= 46 else BLUE)

    def hit(e):
        k = on(e.x, e.y)
        with open(log, "a") as f:
            f.write(("nothing" if k is None else NAMES[k]) + "\n")

    c.bind("<Motion>", over)
    c.bind("<Button-1>", hit)
    root.update()
    with open(log, "w") as f:
        f.write(f"{t0}\n")
    step()
    root.mainloop()


if __name__ == "__main__":
    main()
