" ansi.vim - edit ANSI-colored text as [#hex] color tags.
"
" On read, escapes are shown as [b#rrggbb] (bold), [#rrggbb] (plain) and []
" (reset). On write, the tags are turned back into ANSI escape codes, so the
" file on disk keeps real ANSI. F2 shows the raw escapes, F4 returns to the
" tag view.
if exists('g:loaded_ansi_vim')
  finish
endif
let g:loaded_ansi_vim = 1

function! s:Hex(line) abort
  let l = substitute(a:line,
        \ '\e\[1;38;2;\(\d\+\);\(\d\+\);\(\d\+\)m',
        \ '\=printf("[b#%02x%02x%02x]", str2nr(submatch(1)), str2nr(submatch(2)), str2nr(submatch(3)))',
        \ 'g')
  let l = substitute(l,
        \ '\e\[38;2;\(\d\+\);\(\d\+\);\(\d\+\)m',
        \ '\=printf("[#%02x%02x%02x]", str2nr(submatch(1)), str2nr(submatch(2)), str2nr(submatch(3)))',
        \ 'g')
  return substitute(l, '\e\[0m', '[]', 'g')
endfunction

function! s:AnsiColor(bold, hex) abort
  let r = str2nr(a:hex[0:1], 16)
  let g = str2nr(a:hex[2:3], 16)
  let b = str2nr(a:hex[4:5], 16)
  return "\e[" . (a:bold ? "1;" : "") . "38;2;" . r . ";" . g . ";" . b . "m"
endfunction

function! s:Ansi(line) abort
  let l = substitute(a:line, '\[b#\(\x\{6}\)\]',
        \ '\=s:AnsiColor(1, submatch(1))', 'g')
  let l = substitute(l, '\[#\(\x\{6}\)\]',
        \ '\=s:AnsiColor(0, submatch(1))', 'g')
  return substitute(l, '\[\]', "\e[0m", 'g')
endfunction

function! s:Highlight() abort
  syntax match ansiTag /\[b\?#\x\{6}\]/
  highlight ansiTag guifg=#888b9c ctermfg=245
  syntax match ansiResetTag /\[\]/
  highlight ansiResetTag guifg=#585b70 ctermfg=240
endfunction

function! s:Read() abort
  let file = expand('<afile>')
  if !filereadable(file)
    return
  endif
  call setline(1, map(readfile(file), {_, line -> s:Hex(line)}))
  setlocal nomodified
  call s:Highlight()
endfunction

function! s:Write() abort
  let file = expand('<afile>')
  call writefile(map(getline(1, '$'), {_, line -> s:Ansi(line)}), file)
  setlocal nomodified
endfunction

command! -buffer AnsiRaw
      \ call setline(1, map(getline(1, '$'), {_, l -> s:Ansi(l)}))
command! -buffer AnsiHex
      \ call setline(1, map(getline(1, '$'), {_, l -> s:Hex(l)}))
      \ | setlocal nomodified

nnoremap <silent> <buffer> <F2> :AnsiRaw<CR>
nnoremap <silent> <buffer> <F4> :AnsiHex<CR>

augroup ansi_hex
  autocmd!
  autocmd BufReadCmd *.txt call s:Read()
  autocmd BufWriteCmd *.txt call s:Write()
augroup END
