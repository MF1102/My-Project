const navbar = document.querySelector('.nav');
console.log('navbor', navbar);

window.addEventListener('scroll', function () { 
    if(this.window.pageYOffset > 100){
        navbar.classList.add('navbar-fixed');
    } 
    else {
        navbar.classList.remove('navbar-fixed');
    }
});