function changeImage(index) {
  const player = document.querySelector('#player');
  console.log('player', player);
  switch (index) {
    case '1':
      player.innerHTML = ` <img src="./images/TKU1.png" style="width: 100%; height: auto" />`;
      break;
    case '2':
      player.innerHTML = ` <img src="./images/TKU2.png" style="width: 100%; height: auto" />`;
      break;
    case '3':
      player.innerHTML = `<img src="./images/TKU3.png" width: 100%; height: auto />`;
      break;
    case '4':
      player.innerHTML = ` <img src="./images/TKU4.png" style="width: 100%; height: auto" />`;
      break;
    case '5':
      player.innerHTML = ` <img src="./images/TKU5.png" style="width: 100%; height: auto" />`;
      break;
  }
}

function showTKU60() {
  const p = document.querySelector('#menu1');
}

function clearMenu1All() {
  const p = document.querySelector('#menu1');
  p.addEventListener((e) => {
    e = [];
  });
}
