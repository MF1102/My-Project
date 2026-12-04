let c, f;
c = Number(prompt("Enter a temperature in C: ")).toFixed(2);    //跳出視窗並使用者可輸入,toFixed(...)轉成小數點幾位
console.log('c', c);
f = (c * 9.0 / 5 + 32).toFixed(2);
const output = `${c} C = ${f} F`;   //'${..} like '%d' in C program'
console.log(output);

const result = document.querySelector('.result');
result.textContent = output;