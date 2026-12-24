const buttons = document.querySelectorAll('button');
const preview = document.querySelector('.stage img');
buttons.forEach(button => button.onclick = () => {
  buttons.forEach(other => other.setAttribute('aria-pressed', String(button === other)));
  preview.src = button.dataset.image;
  preview.alt = button.dataset.alt;
});
