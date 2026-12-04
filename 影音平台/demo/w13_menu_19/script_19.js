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
  menu.map((item) => {
    return item.category;
  })
);
// console.log('MenuCategories', MenuCategories);

const categories = ['all', ...MenuCategories];
console.log('categories', categories);

const displayMenuButtons = (categories) => {
  let displayButtons = categories
    .map((category) => {
      return `<button type="button" class="filter-btn" data-id="${category}">${category}</button>\n`;
    })
    .join('');
  // console.log('displayButtons\n', displayButtons);
  btnContainer.innerHTML = displayButtons;

  const filterBtns = document.querySelectorAll('.filter-btn');
  console.log('filterBtns', filterBtns);
  filterBtns.forEach((btn) => { //foreach用來修改陣列
    btn.addEventListener('click', (e) => {
      console.log('data-id', e.currentTarget.dataset.id);
      const category = e.currentTarget.dataset.id;
      const filterMenu = menu.filter((item) => item.category === category); //fliter用於過濾
      if (category === 'all') {
        displayMenuItems(menu);
      } else {
        displayMenuItems(filterMenu);
      }
    });
  });
};

window.addEventListener('DOMContentLoaded', () => {
  displayMenuItems(menu);
  displayMenuButtons(categories);
});
