const bmiResult = document.querySelector('#result');
const suggest = document.querySelector('#suggest');
const calculateBtn = document.querySelector('#calculate');
const inputHeight = document.querySelector('#height');
const inputWeight = document.querySelector('#weight');

function bmiCalc_19(height, weight) {
  height = height / 100; // Convert height from cm to meters
  return weight / (height * height);
}

function outputResult(resultText) {
  bmiResult.textContent = resultText;
  console.log('Result:', resultText);
}

function outputSuggest(suggestionText) {
  suggest.textContent = suggestionText;
  console.log('Suggestion:', suggestionText);
}

function bmiCalcSuggestion_19() {
  let height = parseInt(inputHeight.value);
  let weight = parseInt(inputWeight.value);
  let bmi = bmiCalc_19(height, weight).toFixed(2);

  let resultText = `Your BMI is ${bmi}`;
  let suggestionText;

  if (bmi < 18.5) {
    suggestionText = `Consider gaining at least ${(bmi - 18.5).toFixed(
      2
    )} kg to normal`;
  } else if (bmi >= 18.5 && bmi < 24) {
    suggestionText = `Your BMI is in the normal range.`;
  } else {
    suggestionText = `Consider losing at least ${(bmi - 24).toFixed(
      2
    )} kg to normal`;
  }

  outputResult(resultText);
  outputSuggest(suggestionText);
}

function initializeBMIHandler() {
  calculateBtn.addEventListener('click', bmiCalcSuggestion_19);
}

window.addEventListener('DOMContentLoaded', initializeBMIHandler);
