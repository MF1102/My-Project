const o = 'o';
const x = 'x';
let turn = 0;
let done = false;

const container = document.querySelector('#container');

const allLi = document.querySelectorAll('#board li');   //'All' about all
const resetBtn = document.querySelector('#reset');

console.log('container', container);
console.log('allLi', allLi);
console.log('resetBtn', resetBtn);

function reset(){
    allLi.forEach( (item) => {  //"forEach" like "for" in C program 
        item.classList = '';  //change contant in class 
        item.textContent = '+';  //change text
    });
    container.style.backgroundColor = '#666';  //change background color
    turn = 0;
    done = false;
}

const checkWin = (player) => {
    let p = [];
    allLi.forEach((item) => {
        p.push(item.classList.contains(player));
    });
    console.log('p', p);
    const [p1,p2,p3,p4,p5,p6,p7,p8,p9] = p;
    if(
        (p1 && p2 && p3) || 
        (p4 && p5 && p6) || 
        (p7 && p8 && p9) ||
        (p1 && p4 && p7) ||
        (p2 && p5 && p8) ||
        (p3 && p6 && p9) ||
        (p1 && p5 && p9) ||
        (p3 && p5 && p7) 
    )
        return true;
    else return false;
};

const winMessage = (player) => {
    if(player === 'o'){
        container.style.backgroundColor = 'rgba(144, 238, 144, 0.5)';
    }
    else{
        container.style.backgroundColor = 'rgba(240, 118, 128, 0.726)';
    }
    alert(`player ${player} wins`);
};

allLi.forEach((item) => {
    item.addEventListener('click', () => {
        if(item.classList.contains('disabled')){    //"disable"用來停止
            alert('already filled');    //對話框
        }
        else {
            if(turn % 2 === 0) {   //'===' is =, but c language is '=='
                item.textContent = 'o';
                //item.classList = ' o disabled';
                item.classList.add('o', 'disabled');
                if(checkWin(o)){
                    winMessage(o);
                    done = true;
                }
            }
            else if (turn % 2 === 1){
                item.textContent = 'x';
                item.classList.add('x', 'disabled');
                if(checkWin(x)){
                    winMessage(x);
                    done = true;
                }
            }
    
            if(!done && turn < 8){
                turn++;
            }
            else if(!done && turn >= 8){
                alert(`tie`);
            }
        }
    });
});

resetBtn.addEventListener('click', reset);