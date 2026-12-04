function showdemo(week) {
  const p = document.querySelector('.show-classdemo');
  console.log('p', p);
  switch (week) {
      case 2:
          p.innerHTML =`<iframe src="./demo/w02_19/index.html" width=100% height=100%/>`;
          break;
      case 3:
          p.innerHTML =`<iframe src="./demo/w03_19/index.html" width=100% height=100%/>`;
          break;
      case 4:
          p.innerHTML =`<iframe src="./demo/w04_19/index.html" width=100% height=100%/>`;
          break;
      case 5:
          p.innerHTML =`<iframe src="./demo/w05_19/index.html" width=100% height=100%/>`;
          break;
      case 6:
          p.innerHTML =`<iframe src="./demo/w06_19/index.html" width=100% height=100%/>`;
          break;
      case 7:
          p.innerHTML =`<iframe src="./demo/megamenu.html" width=100% height=100% />`;
          break;
      case 11:
          p.innerHTML =`<iframe src="./demo/w11_mid-2_19/p5_19.html" width=100% height=100% />`;
          break;
      default:
          break;
  }
}

// set year
date.innerHTML = new Date().getFullYear();
