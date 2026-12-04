import { bmi_data } from "./data_19.js";

let bmi_data_19 = bmi_data;

console.log('bmi_data', bmi_data);


function bmiCalc_19 (height, weight){
    return weight / (height * height);
}

function bmiCalcResult_19(height, weight){
    let bmi = bmiCalc_19(height, weight).toFixed(2);
    console.log(`For (h,m) = (${height},${weight}), the BMI = ${bmi}`);
}

function bmiDataCalc_19(data) {
    data.forEach(function (item) {
        bmiCalcResult_19(item.height, item.weight)
    });
}

bmiDataCalc_19(bmi_data_19);

//////////////////////////////////////////////////////////////////

function bmi_normal_low(height){
    return 18.5 * height * height;
}

function bmi_normal_high(height){
    return 24 * height * height;
}


function bmiCalcSuggestion_19(height, weight){
    let bmi = bmiCalc_19(height, weight).toFixed(2);
    if (bmi < 18.5){
        let normal_low = bmi_normal_low(height);
        console.log(`For (h,m) = (${height},${weight}), the BMI = ${bmi} which is ${(normal_low - weight).toFixed(2)} kg lower than normal`);
    }
    else if (bmi < 24){
        console.log(`For (h,m) = (${height},${weight}), the BMI = ${bmi} which is normal.`);
    }
    else {
        let normal_high = bmi_normal_high(height);
        //console.log('normal_high', normal_high);
        console.log(`For (h,m) = (${height},${weight}), the BMI = ${bmi} which is ${(weight - normal_high).toFixed(2)} kg higher than normal`);
    }
}

function bmiDataCalc_19Suggestion(data) {
    data.forEach(function (item) {
        bmiCalcSuggestion_19(item.height, item.weight)
    });
}

bmiDataCalc_19Suggestion(bmi_data_19);
