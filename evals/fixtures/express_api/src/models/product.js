class Product {
  constructor({ id, name, priceCents, stock }) {
    this.id = id;
    this.name = name;
    this.priceCents = priceCents;
    this.stock = stock;
  }
}

module.exports = { Product };

