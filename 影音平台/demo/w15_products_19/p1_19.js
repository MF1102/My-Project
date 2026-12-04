// import { products_19, all_products_19 } from './p1_data_19.js';

let products_19 = [];

const productContainer = document.querySelector('.products-container');

console.log('products_19', products_19);

const DisplayProducts = (products) => {
  let displayProduct = products
    .map((item) => {
      const { id, title, price, category, img } = item;
      return `<div class="single-product">
    <img
      src=${img}
      class="single-product-img img"
      alt="high-back bench"
    />
    <footer>
      <h3 class="name">${title} (${id})</h3>
      <span class="price">${price}</span>
    </footer>
  </div>`;
    })
    .join();
  productContainer.innerHTML = displayProduct;
};

document.addEventListener('DOMContentLoaded', () => {
  DisplayProducts(products_19);
});
