import menu from './data_19.js';

const sectionCenter = document.querySelector('.section-center');
const btnContainer = document.querySelector('.btn-container');

console.log('menu', menu);

const displayMenuItems = (menu) => {
  let displayMenu = menu
    .map((item) => {  //map用來創造陣列
      const { id, title, category, price, img, desc } = item;
      return ` <article class="menu-item">
    <img
      src=${img}
      alt="buttermilk"
      pancakes=""
      class="photo"
    />
    <div class="item-info">
      <header>
        <h4>${title}</h4>
        <h4 class="price">$${price}</h4>
      </header>
      <p class="item-text">
        ${desc}
      </p>
    </div>
  </article>`;
    })
    .join(''); //將return從陣列變字串
  // console.log('displayMenu', displayMenu);
  sectionCenter.innerHTML = displayMenu;
};

// const categories = ['all', 'breakfast', 'lunch', 'dinner', 'shakes'];

const MenuCategories = new Set(
  menu.map((item) => {  //map用來創造陣列
    return item.category;
  })
);

console.log('MenuCategories', MenuCategories);

const categories = ['all', ...MenuCategories];

console.log('categories', categories);

const displayMenuButtons = (categories) => {
  let displayButtons = categories
    .map((item) => {  //map用來創造陣列
      return `<button type="button" class="filter-btn" data-id="${item}">${item}</button>`;
    })
    .join('');
  // console.log('displayButtons', displayButtons);
  btnContainer.innerHTML = displayButtons;
};

window.addEventListener('DOMContentLoaded', () => {
  displayMenuItems(menu);
  displayMenuButtons(categories);
});
