// import { products_19, all_products_19 } from './p1_data_19.js';

const url = 'https://www.course-api.com/javascript-store-products';

let products_19 = [];

const productContainer = document.querySelector('.products-container');

const fetchData = async (url) => {
  try {
    const response = await fetch(url);
    const data = await response.json();
    console.log('fetchdata', data);
    return data;
  } catch (error) {
    console.log(error);
  }
};

// console.log('products_19', products_19);

const DisplayProducts = (products) => {
  let displayProduct = products
    .map((item) => {
      const { id, name, price, category, image } = item.fields;
      return `<div class="single-product">
    <img
      src=${image[0].url}
      class="single-product-img img"
      alt=${name}
    />
    <footer>
      <h3 class="name">${name}</h3>
      <span class="price">${price}</span>
    </footer>
  </div>`;
    })
    .join();
  productContainer.innerHTML = displayProduct;
};

document.addEventListener('DOMContentLoaded', async () => {
  products_19 = await fetchData(url);
  DisplayProducts(products_19);
});
