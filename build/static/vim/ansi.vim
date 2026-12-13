" ansi.vim - edit ANSI-colored text as [#hex] color tags.
"
" On read, escapes are shown as [b#rrggbb] (bold), [#rrggbb] (plain) and []
" (reset). On write, the tags are turned back into ANSI escape codes, so the
" file on disk keeps real ANSI. F2 shows the tags, F3 hides them and paints
" the text in its colors.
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

function! s:Spans() abort
  call clearmatches()
  let colors = {}
  for lnum in range(1, line('$'))
    let line = getline(lnum)
    let pos = 0
    let color = ''
    while 1
      let m = matchstrpos(line, '\[b\?#\x\{6}\]\|\[\]', pos)
      if m[1] < 0
        break
      endif
      let seg = strpart(line, pos, m[1] - pos)
      if !empty(color) && !empty(seg)
        if !has_key(colors, color)
          let colors[color] = len(colors) + 1
          execute 'highlight ansiP' . colors[color] . ' guifg=#' . color . ' ctermfg=NONE'
        endif
        call matchaddpos('ansiP' . colors[color], [[lnum, pos + 1, len(seg)]], 10)
      endif
      let token = m[0]
      let color = token == '[]' ? '' : matchstr(token, '\x\{6}')
      let pos = m[2]
    endwhile
    if !empty(color) && pos < len(line)
      if !has_key(colors, color)
        let colors[color] = len(colors) + 1
        execute 'highlight ansiP' . colors[color] . ' guifg=#' . color . ' ctermfg=NONE'
      endif
      call matchaddpos('ansiP' . colors[color], [[lnum, pos + 1, len(line) - pos]], 10)
    endif
  endfor
endfunction

function! s:ColorView() abort
  let mod = &modified
  if match(getline(1, '$'), '\e\[') >= 0
    call setline(1, map(getline(1, '$'), {_, l -> s:Hex(l)}))
  endif
  syntax clear
  syntax match ansiTag /\[b\?#\x\{6}\]/ conceal
  syntax match ansiResetTag /\[\]/ conceal
  setlocal conceallevel=3 concealcursor=nvic
  augroup ansi_color_view
    autocmd! * <buffer>
    execute 'autocmd TextChanged,InsertLeave <buffer> call <SID>Spans()'
  augroup END
  call s:Spans()
  if !mod
    setlocal nomodified
  endif
endfunction

function! s:ToRaw() abort
  let mod = &modified
  call setline(1, map(getline(1, '$'), {_, l -> s:Ansi(l)}))
  syntax clear
  call clearmatches()
  execute 'autocmd! ansi_color_view * <buffer>'
  setlocal conceallevel=0
  if !mod
    setlocal nomodified
  endif
endfunction

function! s:ToHex() abort
  let mod = &modified
  call setline(1, map(getline(1, '$'), {_, l -> s:Hex(l)}))
  syntax clear
  call clearmatches()
  execute 'autocmd! ansi_color_view * <buffer>'
  call s:Highlight()
  setlocal conceallevel=0
  if !mod
    setlocal nomodified
  endif
endfunction

command! -buffer AnsiRaw call s:ToRaw()
command! -buffer AnsiHex call s:ToHex()
command! -buffer AnsiColor call s:ColorView()

nnoremap <silent> <buffer> <F2> :AnsiRaw<CR>
nnoremap <silent> <buffer> <F3> :AnsiColor<CR>
nnoremap <silent> <buffer> <F4> :AnsiHex<CR>

augroup ansi_hex
  autocmd!
  autocmd BufReadCmd *.txt call s:Read()
  autocmd BufWriteCmd *.txt call s:Write()
augroup END
