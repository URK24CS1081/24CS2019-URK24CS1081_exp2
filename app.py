
import os
import sqlite3

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)
app.secret_key = os.environ.get(
    "SECRET_KEY", "development-key-change-before-deployment"
)

DATABASE = "food.db"


# ---------------- DATABASE CONNECTION ----------------

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------------- DATABASE INITIALIZATION ----------------

def init_db():
    conn = get_db()

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS food_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            total REAL NOT NULL,
            payment_method TEXT NOT NULL,
            status TEXT DEFAULT 'Placed',
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            food_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id),
            FOREIGN KEY(food_id) REFERENCES food_items(id)
        );
    """)

    count = conn.execute(
        "SELECT COUNT(*) FROM food_items"
    ).fetchone()[0]

    if count == 0:
        food_items = [
            ("Margherita Pizza", "Classic cheese pizza", 199),
            ("Veg Burger", "Fresh vegetable burger", 99),
            ("Chicken Biryani", "Traditional chicken biryani", 249),
            ("White Sauce Pasta", "Creamy pasta", 179),
            ("French Fries", "Crispy potato fries", 89),
            ("Paneer Tikka", "Grilled paneer cubes", 189),
        ]

        conn.executemany("""
            INSERT INTO food_items (name, description, price)
            VALUES (?, ?, ?)
        """, food_items)

    conn.commit()
    conn.close()


# ---------------- HOME ----------------

@app.route("/")
def home():
    return render_template("index.html")


# ---------------- REGISTER ----------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not username or not email or len(password) < 6:
            flash("Enter all details. Password must have at least 6 characters.")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO users (username, email, password)
                VALUES (?, ?, ?)
            """, (username, email, hashed_password))

            conn.commit()
            flash("Registration successful! Please login.")

            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            flash("This email is already registered.")

        finally:
            conn.close()

    return render_template("register.html")


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()

        user = conn.execute("""
            SELECT * FROM users WHERE email = ?
        """, (email,)).fetchone()

        conn.close()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]

            flash("Welcome back!")
            return redirect(url_for("menu"))

        flash("Invalid email or password.")

    return render_template("login.html")


# ---------------- LOGOUT ----------------

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


# ---------------- RESTAURANT MENU ----------------

@app.route("/menu")
def menu():

    conn = get_db()
    items = conn.execute(
        "SELECT * FROM food_items"
    ).fetchall()
    conn.close()

    return render_template("menu.html", items=items)


# ---------------- ADD TO CART ----------------

@app.route("/add_to_cart/<int:food_id>", methods=["POST"])
def add_to_cart(food_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()

    food = conn.execute("""
        SELECT id FROM food_items WHERE id = ?
    """, (food_id,)).fetchone()

    conn.close()

    if food:
        cart = session.get("cart", {})
        key = str(food_id)

        cart[key] = cart.get(key, 0) + 1

        session["cart"] = cart
        flash("Item added to cart!")
    else:
        flash("Food item not found.")

    return redirect(url_for("menu"))


# ---------------- VIEW CART ----------------

@app.route("/cart")
def cart():

    if "user_id" not in session:
        return redirect(url_for("login"))

    cart_data = session.get("cart", {})
    cart_items = []
    total = 0

    conn = get_db()

    for food_id, quantity in cart_data.items():

        food = conn.execute("""
            SELECT * FROM food_items WHERE id = ?
        """, (int(food_id),)).fetchone()

        if food:
            subtotal = food["price"] * quantity

            cart_items.append({
                "id": food["id"],
                "name": food["name"],
                "price": food["price"],
                "quantity": quantity,
                "subtotal": subtotal
            })

            total += subtotal

    conn.close()

    return render_template(
        "cart.html",
        cart_items=cart_items,
        total=total
    )


# ---------------- REMOVE FROM CART ----------------

@app.route("/remove_from_cart/<int:food_id>", methods=["POST"])
def remove_from_cart(food_id):

    cart_data = session.get("cart", {})
    cart_data.pop(str(food_id), None)

    session["cart"] = cart_data

    return redirect(url_for("cart"))


# ---------------- CHECKOUT ----------------

@app.route("/checkout", methods=["GET", "POST"])
def checkout():

    if "user_id" not in session:
        return redirect(url_for("login"))

    cart_data = session.get("cart", {})

    if not cart_data:
        flash("Your cart is empty.")
        return redirect(url_for("menu"))

    conn = get_db()

    # Recalculate prices from the database
    total = 0
    order_items = []

    for food_id, quantity in cart_data.items():

        food = conn.execute("""
            SELECT * FROM food_items WHERE id = ?
        """, (int(food_id),)).fetchone()

        if not food or not isinstance(quantity, int) or quantity < 1:
            conn.close()
            flash("Invalid cart. Please try again.")
            session.pop("cart", None)
            return redirect(url_for("menu"))

        total += food["price"] * quantity

        order_items.append((food["id"], quantity))

    if request.method == "POST":

        payment_method = request.form.get("payment_method")

        if payment_method not in ["Cash on Delivery", "Demo Online Payment"]:
            conn.close()
            flash("Please select a valid payment method.")
            return redirect(url_for("checkout"))

        cursor = conn.execute("""
            INSERT INTO orders (user_id, total, payment_method)
            VALUES (?, ?, ?)
        """, (session["user_id"], total, payment_method))

        order_id = cursor.lastrowid

        for food_id, quantity in order_items:
            conn.execute("""
                INSERT INTO order_items (order_id, food_id, quantity)
                VALUES (?, ?, ?)
            """, (order_id, food_id, quantity))

        conn.commit()
        conn.close()

        session.pop("cart", None)

        flash("Your order has been placed successfully!")
        return redirect(url_for("orders"))

    conn.close()

    return render_template("checkout.html", total=total)


# ---------------- ORDER HISTORY ----------------

@app.route("/orders")
def orders():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db()

    user_orders = conn.execute("""
        SELECT * FROM orders
        WHERE user_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    conn.close()

    return render_template(
        "orders.html",
        orders=user_orders
    )


# ---------------- RUN APPLICATION ----------------

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
