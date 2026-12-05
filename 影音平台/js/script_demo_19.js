function showdemo(week) {
  const p = document.querySelector('.show-classdemo');
  console.log('p', p);
  switch (week) {
    case 'w1':
      p.innerHTML = `<iframe src="./影音平台/demo/w01_dom_19/index.html" width="100%" height="100%" />`;
      break;
    case 'w2':
      p.innerHTML = `<iframe src="./影音平台/demo/w02_tictactoe_19/tictactoe_19.html" width="100%" height="100%" />`;
      break;
    case 'w3-1':
      p.innerHTML = `<iframe src="./影音平台/demo/w03_basics_19/p1_19/p1_19.html" width="100%" height="100%" />`;
      break;
    case 'w3-2':
      p.innerHTML = `<iframe src="./影音平台/demo/w03_basics_19/p2_19/p2_19.html" width="100%" height="100%" />`;
      break;
    case 'w3-3':
      p.innerHTML = `<iframe src="./影音平台/demo/w03_basics_19/p3_19/p3_19.html" width="100%" height="100%" />`;
      break;
    case 'w4-4':
      p.innerHTML = `<iframe src="./影音平台/demo/w04_basics_19/p4_19/p4_19.html" width="100%" height="100%" />`;
      break;
    case 'w4-5':
      p.innerHTML = `<iframe src="./影音平台/demo/w04_basics_19/p5_19/p5_19.html" width="100%" height="100%" />`;
      break;
    case 'w4-6':
      p.innerHTML = `<iframe src="./影音平台/demo/w04_basics_19/p6_19/p6_19.html" width="100%" height="100%" />`;
      break;
    case 'w15':
      p.innerHTML = `<iframe src="./影音平台/demo/w15_products_19/products_supa_19.html" width="100%" height="100%" />`;
      break;
    case 'w5':
      p.innerHTML = `<iframe src="./影音平台/demo/w05_menu_19/index.html" width="100%" height="100%" />`;
      break;
    case 'mid-p1_19':
      p.innerHTML = `<iframe src="./影音平台/exam/w9/mid21_19/p1_19/p1_19.html" width="100%" height="100%" />`;
      break;
    case 'mid-p2_19':
      p.innerHTML = `<iframe src="./影音平台/exam/w9/mid21_19/p2_19/p2_19.html" width="100%" height="100%" />`;
      break;
    case 'mid-p3_19':
      p.innerHTML = `<iframe src="./影音平台/exam/w9/mid21_19/p3_19/p3_19.html" width="100%" height="100%" />`;
      break;
    case 'Final':
      p.innerHTML = `<iframe src="./影音平台/final_exam/index.html" width="100%" height="100%" />`;
      break;
    case 'project':
      p.innerHTML = `<iframe src="./影音平台/final_exam/index.html" width="100%" height="100%" />`;
      break;
    case 'final-project':
      p.innerHTML = `<iframe src="./專題final/index.html" width="100%" height="100%" />`;
      break;
    case 'myself':
      p.innerHTML = `<iframe src="./myself/index.html" width="100%" height="100%" />`;
      break;
  }
}
