from flask import Flask, request, jsonify

app = Flask(__name__)


@app.route("/")
def home():
    return jsonify({"status": "ok", "message": "Server running"})


@app.route("/join", methods=["GET"])
@app.route("/api/join", methods=["GET"])
def join():
    uid = request.args.get("uid", "").strip()
    pwd = request.args.get("pass", "").strip()
    clan_id = request.args.get("clan_id", "").strip()
    region = request.args.get("region", "BD").strip()

    if not uid or not clan_id:
        return jsonify({
            "success": False,
            "message": "uid and clan_id are required"
        }), 400

    return jsonify({
        "success": True,
        "region": region,
        "clan_id": clan_id,
        "player": {
            "uid": uid,
            "nickname": f"Player_{uid[-4:]}"
        },
        "auth_provided": bool(pwd)
    }), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
