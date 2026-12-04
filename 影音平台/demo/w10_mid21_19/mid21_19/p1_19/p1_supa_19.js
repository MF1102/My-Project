// import { products_19, all_products_19 } from './p1_data_19.js';
import { _supabase } from './clientSupabase_19.js';

console.log('_supabase', _supabase);

let products_19 = [];

const getProductsSupabase_19 = async () => {
  try {
    let { data, error } = await _supabase.from('product_19').select('*');
    console.log('product data', data);
    return data;
  } catch (error) {
    console.log(error);
  }
};

const productContainer = document.querySelector('.products-container');

console.log('products_19', products_19);

const displayProducts = (products) => {
  let productsContent = products
    .map((product) => {
      const { id, title, price, category, img, remote_url } = product;
      return `<div class="single-product">
      <img
        src=${img}
        class="single-product-img img"
        alt=${title}
      />
      <footer>
        <h3 class="name">${title} (${id})</h3>
        <span class="price">${price}</span>
      </footer>
    </div>`;
    })
    .join('');
  productContainer.innerHTML = productsContent;
};

// async代表非同步，搭配await一起使用
document.addEventListener('DOMContentLoaded', async () => {
  products_19 = await getProductsSupabase_19();
  displayProducts(products_19);
});
