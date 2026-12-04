let c, f;

const userInput = document.querySelector('#input-number');
const Cbtn = document.querySelector('#btn-c');
const Fbtn = document.querySelector('#btn-f');
const Results = document.querySelector('#results')

console.log(Cbtn);
console.log(Fbtn);

function getUserInput() {
    return parseFloat(userInput.value);
}

function outputResult(result) {
    Results.textContent = result;
}

function C(){
    c = (getUserInput() * 9.0 / 5 + 32).toFixed(2);
    const output = `${getUserInput()} C = ${c} F`;
    outputResult(output);
}

Cbtn.addEventListener("click", C);

function F(){
    f = ((getUserInput() - 32) * 5.0 / 9).toFixed(2);
    const output = `${getUserInput()} F = ${f} C`;
    outputResult(output);
}

Fbtn.addEventListener("click", F);
