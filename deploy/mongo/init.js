const board = db.getSiblingDB("noticeboard");
const password = process.env.MONGO_APP_PASSWORD;
if (!password || password.length < 16) {
  throw new Error("Set MONGO_APP_PASSWORD before initializing MongoDB.");
}
board.createUser({
  user: "noticeboard",
  pwd: password,
  roles: [{ role: "readWrite", db: "noticeboard" }],
});
