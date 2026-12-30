const help = document.querySelector('dialog');
document.querySelector('#help').addEventListener('click', () => help.showModal());

const input = document.querySelector('#photo');
if (input) {
  const preview = document.querySelector('#preview');
  const nameLabel = document.querySelector('#file-name');
  input.addEventListener('change', () => {
    const file = input.files[0];
    if (preview.src) URL.revokeObjectURL(preview.src);
    preview.removeAttribute('src');
    preview.hidden = true;
    input.setCustomValidity('');
    nameLabel.textContent = file ? file.name : 'Choose a photo';
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      input.setCustomValidity('Choose a photo of 5 MB or less.');
      input.reportValidity();
      return;
    }
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
  });
}
