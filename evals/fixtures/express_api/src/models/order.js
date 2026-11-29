class Order {
  constructor({ id, productId, quantity, total }) {
    this.id = id;
    this.productId = productId;
    this.quantity = quantity;
    this.total = total;
  }
}

module.exports = { Order };

